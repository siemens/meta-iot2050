# SPDX-License-Identifier: MIT
"""Single writer and reconnectable results for all firmware targets."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import logging
from pathlib import Path
import queue
import sqlite3
import threading
import time
import uuid

import grpc

from gRPC import iot2050_firmware_pb2 as pb


class RequestError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class UpdateFailed(Exception):
    def __init__(self, code, message, components=()):
        super().__init__(message)
        self.code = code
        self.components = components


def operation_id(value):
    try:
        return str(uuid.UUID(value))
    except ValueError as error:
        raise RequestError(grpc.StatusCode.INVALID_ARGUMENT, 'Expected an operation UUID') from error


def current_status(snapshot):
    reply = pb.OperationStatus()
    reply.CopyFrom(snapshot)
    if snapshot.state != pb.RUNNING:
        reply.message += ' (could not save operation result)'
    return reply


class Operations:
    """Persist admission and completion. Progress stays in memory."""

    def __init__(self, directory):
        directory = Path(directory)
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._db = sqlite3.connect(directory / 'operations.db', check_same_thread=False)
        self._db.execute('CREATE TABLE IF NOT EXISTS operations (id TEXT PRIMARY KEY, status BLOB)')
        self._lock = threading.Lock()
        self._writer = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._preparing = None
        self._current = None
        for status in self.history():
            if status.state == pb.RUNNING:
                status.state = pb.INTERRUPTED
                status.finished_at = int(time.time())
                status.code = status.stage = 'interrupted'
                status.message = 'Firmware service restarted. Hardware state is unknown.'
                self._finish(status)

    def close(self):
        self._pool.shutdown(wait=True)
        self._db.close()

    def history(self):
        with self._lock:
            rows = self._db.execute('SELECT status FROM operations WHERE status IS NOT NULL '
                                    'ORDER BY rowid DESC LIMIT 10')
            statuses = [pb.OperationStatus.FromString(row[0]) for row in rows]
            if (statuses and self._current is not None and
                    statuses[0].operation_id == self._current.operation_id):
                statuses[0] = current_status(self._current)
            return statuses

    def get(self, value):
        key = operation_id(value) if value else None
        with self._lock:
            if self._preparing is not None and self._preparing.operation_id == key:
                return current_status(self._preparing)
        for status in self.history():
            if not key or status.operation_id == key:
                return status
        raise RequestError(grpc.StatusCode.NOT_FOUND, 'Firmware operation not found')

    def _prepare(self, initial, prepare, resources):
        # A reconnect can query the UUID while we copy the inputs. Only
        # admitted writes belong in history and survive a service restart.
        initial.started_at = int(time.time())
        initial.state = pb.RUNNING
        initial.stage = 'preparing-inputs'
        initial.message = 'Preparing firmware inputs'
        with self._lock:
            if self._db.execute('SELECT 1 FROM operations WHERE id = ?',
                                (initial.operation_id,)).fetchone():
                raise RequestError(grpc.StatusCode.ALREADY_EXISTS,
                                   'Operation ID already used; query its status')
            self._preparing = current_status(initial)
        try:
            execute = prepare(resources)
            initial.stage = 'starting'
            initial.message = 'Firmware operation started'
            self._admit(initial)
            return execute
        finally:
            with self._lock:
                self._preparing = None

    def _admit(self, status):
        with self._lock, self._db:
            self._db.execute('INSERT INTO operations VALUES (?, ?)',
                             (status.operation_id, status.SerializeToString()))
            # Retain only IDs for older writes so a delayed duplicate cannot replay one.
            self._db.execute('UPDATE operations SET status = NULL WHERE rowid = '
                             '(SELECT rowid FROM operations ORDER BY rowid DESC LIMIT 1 OFFSET 10)')

    def _finish(self, status):
        with self._lock:
            with self._db:
                self._db.execute('UPDATE operations SET status = ? WHERE id = ?',
                                 (status.SerializeToString(), status.operation_id))
            self._current = None

    def _save_result(self, final):
        try:
            self._finish(final)
        except sqlite3.Error:
            logging.exception('Could not persist firmware outcome for %s', final.operation_id)
            with self._lock:
                self._current = final
            # Keep the original result for the next persistence attempt.
            return current_status(final)
        return final

    def stream(self, initial, prepare, context):
        """Only the worker owns the inputs and lock after successful submission."""
        initial.operation_id = operation_id(initial.operation_id)
        if not self._writer.acquire(blocking=False):
            raise RequestError(grpc.StatusCode.RESOURCE_EXHAUSTED, 'Firmware update in progress')
        resources = ExitStack()
        resources.callback(self._writer.release)
        events = queue.Queue(maxsize=32)
        try:
            # The writer lock guarantees any previous worker has finished. A
            # remaining snapshot is its unsaved result. Never overwrite it.
            if self._current is not None:
                try:
                    self._finish(self._current)
                except sqlite3.Error as error:
                    raise RequestError(grpc.StatusCode.UNAVAILABLE,
                                       'Cannot save the previous firmware result') from error
            try:
                execute = self._prepare(initial, prepare, resources)
            except sqlite3.Error as error:
                raise RequestError(grpc.StatusCode.UNAVAILABLE,
                                   'Cannot record firmware operation') from error
            try:
                future = self._pool.submit(self._run, initial, execute, resources, events)
            except RuntimeError:
                initial.state = pb.FAILED
                initial.stage = initial.code = 'worker-unavailable'
                initial.message = 'Could not start firmware worker'
                initial.finished_at = int(time.time())
                self._save_result(initial)
                raise
        except BaseException:
            resources.close()
            raise

        yield initial
        while context.is_active():
            try:
                event = events.get(timeout=0.2)
            except queue.Empty:
                if future.done() and events.empty():
                    yield future.result()
                    return
            else:
                yield event

    def _run(self, initial, execute, resources, events):
        def progress(stage, message=None):
            snapshot = pb.OperationStatus()
            snapshot.CopyFrom(initial)
            snapshot.stage = stage
            snapshot.message = message or stage.replace('-', ' ').capitalize()
            logging.info('%s: %s', initial.operation_id, snapshot.message)
            with self._lock:
                self._current = snapshot
            try:
                events.put_nowait(snapshot)
            except queue.Full:
                pass  # A slow or disconnected reader must never block a write.

        final = pb.OperationStatus()
        final.CopyFrom(initial)
        with resources:
            try:
                result = execute(progress)
                final.state = pb.SUCCEEDED
                final.stage = 'completed'
                final.code = 'ok'
                final.message = result.get('message', 'Firmware operation completed')
                final.reboot_required = result.get('reboot_required', False)
                final.components.extend(result.get('components', ()))
            except Exception as error:
                logging.exception('Operation %s failed', initial.operation_id)
                final.state = pb.FAILED
                final.stage = 'failed'
                final.code = 'operation-failed'
                final.message = 'Firmware operation failed'
                if isinstance(error, UpdateFailed):
                    final.code = error.code
                    final.message = str(error)
                    final.components.extend(error.components)
            final.finished_at = int(time.time())
            return self._save_result(final)
