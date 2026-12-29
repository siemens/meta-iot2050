#!/usr/bin/env python3
#
# Copyright (c) Siemens AG, 2020-2026
#
# Authors:
#  Chao Zeng <chao.zeng@siemens.com>
#  Jan Kiszka <jan.kiszka@siemens.com>
#  Su Bao Cheng <baocheng.su@siemens.com>
#  Li Hua Qian <huaqian.li@siemens.com>
#
# This file is subject to the terms and conditions of the MIT License.  See
# COPYING.MIT file in the top-level directory.
#
import concurrent.futures
import glob
import json
import os
from pathlib import Path
import queue
import sys
import traceback

from fwu_system import (UpgradeError, validate_backup_dir, inspect_firmware,
                        inspect_system_rollback, update_firmware,
                        rollback_firmware, force_update_firmware)
from iot2050_firmware_global import (
    DEFAULT_FIRMWARE_DIR,
    DEFAULT_FIRMWARE_PATTERN,
    DEFAULT_MAX_FIRMWARE_SIZE,
    FIRMWARE_SOCKET_PATH,
)


def serve():
    """Serve Firmware operations through gRPC."""
    import grpc
    from google.protobuf.empty_pb2 import Empty
    from gRPC.iot2050_firmware_pb2 import (
        FirmwareInspection,
        GetStatusReply,
        InspectReply,
        OPERATION_FAILED,
        OPERATION_INTERRUPTED,
        OPERATION_RUNNING,
        OPERATION_SUCCEEDED,
        RollbackInspectionResult,
        RollbackRequest,
        RollbackReply,
        UpdateReply,
        WatchLogsReply,
    )
    from gRPC.iot2050_firmware_pb2_grpc import (
        FirmwareServicer,
        add_FirmwareServicer_to_server,
    )
    from iot2050_firmware_operation_store import (
        FirmwareOperationLogHub,
        FirmwareOperationStore,
    )

    socket_path = FIRMWARE_SOCKET_PATH
    firmware_dir = DEFAULT_FIRMWARE_DIR
    firmware_pattern = DEFAULT_FIRMWARE_PATTERN
    max_firmware_size = DEFAULT_MAX_FIRMWARE_SIZE

    class Service(FirmwareServicer):
        LOG_MESSAGES = {
            "preparing-backup": "Firmware backup started",
            "backing-up": "Backing up ......",
            "backup-ended": "Firmware backup ended",
            "flashing-system": (
                "===================================================\n"
                "IOT2050 firmware update started - DO NOT INTERRUPT!\n"
                "==================================================="
            ),
            "updating-uboot": "Updating uboot ......",
            "updating-env": "Updating env ......",
            "retrying-flash": "Retrying firmware update",
            "preparing-rollback": "Preparing rollback",
        }
        STATE_VALUES = {
            "running": OPERATION_RUNNING,
            "succeeded": OPERATION_SUCCEEDED,
            "failed": OPERATION_FAILED,
            "interrupted": OPERATION_INTERRUPTED,
        }
        def __init__(self):
            self.operation_store = FirmwareOperationStore()
            self.log_hub = FirmwareOperationLogHub()
            self.operations_executor = concurrent.futures.ThreadPoolExecutor(
                max_workers=1
            )

        # Semantic error codes returned to gRPC clients. The numeric
        # ErrorCode values are kept as the CLI exit-code contract.
        ERROR_CODES = {
            3: "backup-failed",
            4: "rollback-failed",
            5: "flashing-failed",
            7: "firmware-incompatible",
            9: "missing-signature",
            10: "missing-key",
            11: "bad-signature",
        }

        @classmethod
        def _message(cls, error):
            messages = {
                3: "Firmware backup failed",
                4: "Firmware rollback failed",
                5: "Firmware flashing or readback failed",
                7: "The firmware package is not compatible with this device",
                9: "The firmware signature is missing",
                10: "The firmware verification key is unavailable",
                11: "The firmware signature is invalid",
            }
            return messages.get(
                getattr(error, "code", None),
                "Firmware operation failed",
            )

        @classmethod
        def _failure(cls, error):
            code = cls.ERROR_CODES.get(
                getattr(error, "code", None), "operation-failed")
            return {
                "ok": False,
                "code": code,
                "message": cls._message(error),
            }

        @staticmethod
        def _firmware_path(requested):
            path = requested
            if not path:
                candidates = sorted(
                    item for item in glob.glob(
                        os.path.join(firmware_dir, firmware_pattern)
                    )
                    if os.path.isfile(item) and not os.path.islink(item)
                )
                path = candidates[-1] if candidates else None
            if path is None:
                raise ValueError("The firmware package is unavailable")
            if os.path.islink(path) or not os.path.isfile(path):
                raise ValueError(
                    "The firmware package must be a regular file")
            if os.path.getsize(path) > max_firmware_size:
                raise ValueError("The firmware package is too large")
            return path

        @classmethod
        def _status_reply(cls, operation):
            return GetStatusReply(
                status=cls.STATE_VALUES.get(operation.get("state"), 0),
                code=operation.get("code", ""),
                message=operation.get(
                    "last_message", operation.get("message", "")
                ),
            )

        def _operation_failure(self, code, message, context):
            context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, message)

        def _submit(self, function, operation_kind, reply_type, context):
            operation = {
                "operation": operation_kind,
                "state": "running",
                "code": "operation-running",
                "message": "Firmware operation is running",
                "last_message": "Firmware operation started",
            }
            if not self.operation_store.admit(operation):
                return self._operation_failure(
                    "firmware-busy",
                    "Firmware operation is already running",
                    context,
                )
            self.log_hub.close()
            self.log_hub.reset()
            self.log_hub.publish("Firmware operation started")

            def progress(stage, message=None):
                try:
                    message = message or self.LOG_MESSAGES.get(
                        stage, stage.replace("-", " ").capitalize()
                    )
                    self.operation_store.update(last_message=message)
                    self.log_hub.publish(message)
                except (OSError, KeyError):
                    pass

            def run():
                operation_record = self.operation_store.read()
                try:
                    details = function(progress)
                    result = json.loads(json.dumps(details or {}, default=str))
                    outcome = {
                        "operation": operation_record.get("operation", "update"),
                        "state": "succeeded",
                        "code": "ok",
                        "message": "Firmware operation completed",
                        "last_message": "Firmware operation completed",
                        "result": result,
                    }
                except Exception as error:
                    outcome = self._failure(error)
                    outcome["operation"] = operation_record.get("operation", "update")
                    outcome["state"] = "failed"
                    outcome["last_message"] = outcome["message"]
                    outcome["error"] = {
                        "code": outcome["code"],
                        "message": outcome["message"],
                    }
                try:
                    self.operation_store.update(**outcome)
                    self.log_hub.publish(outcome["message"])
                except Exception:
                    finalize_error = traceback.format_exc()
                    fallback = {
                        "operation": operation_record.get("operation", "update"),
                        "state": "failed",
                        "code": "operation-finalize-failed",
                        "message": "Firmware operation failed to finalize",
                        "last_message": "Firmware operation failed to finalize",
                        "error": {
                            "code": "operation-finalize-failed",
                            "message": "Firmware operation failed to finalize",
                            "details": finalize_error,
                        },
                    }
                    try:
                        self.operation_store.update(**fallback)
                        self.log_hub.publish(fallback["message"])
                    except Exception:
                        print(finalize_error, file=sys.stderr, flush=True)
                finally:
                    self.log_hub.close()

            self.operations_executor.submit(run)
            return reply_type()

        def _status(self, context):
            try:
                operation = self.operation_store.read()
            except KeyError:
                context.abort(
                    grpc.StatusCode.NOT_FOUND,
                    "No firmware operation has been accepted",
                )
            return self._status_reply(operation)

        def _perform_update(self, request, progress=None):
            firmware_path = self._firmware_path(request.firmware_path)
            backup_dir = validate_backup_dir(request.backup_dir)
            return update_firmware(
                firmware_path,
                backup_dir,
                preserve_list=list(request.preserve_list) or None,
                reset=request.reset,
                backup=not request.no_backup,
                verify_package=not request.no_verify,
                progress=progress,
            )

        def Inspect(self, request, context):
            target = request.WhichOneof("target")
            if target is None:
                context.abort(
                    grpc.StatusCode.INVALID_ARGUMENT,
                    "An inspection target is required",
                )
            try:
                if target == "rollback":
                    inspect_system_rollback()
                    return InspectReply(rollback=RollbackInspectionResult())
                details = inspect_firmware(
                    self._firmware_path(request.package.firmware_path)
                )
                return InspectReply(
                    package=FirmwareInspection(
                        firmware_name=details.get("firmware_name", ""),
                        target_version=details.get("target_version", "") or "",
                        target_board=details.get("target_board", "") or "",
                    )
                )
            except ValueError as error:
                context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(error))
            except UpgradeError as error:
                context.abort(grpc.StatusCode.FAILED_PRECONDITION, str(error))
            except OSError as error:
                context.abort(grpc.StatusCode.UNAVAILABLE, str(error))
            except Exception as error:
                context.abort(
                    grpc.StatusCode.INTERNAL,
                    str(error).strip() or type(error).__name__,
                )

        def Update(self, request, context):
            payload = request.WhichOneof("payload")
            if payload == "package":
                function = lambda progress: self._perform_update(
                    request.package, progress)
            elif payload == "raw":
                try:
                    firmware_path = self._firmware_path(
                        request.raw.firmware_path)
                except ValueError as error:
                    context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(error))
                function = lambda progress: force_update_firmware(
                    firmware_path, progress=progress)
            else:
                context.abort(
                    grpc.StatusCode.INVALID_ARGUMENT,
                    "An update payload is required",
                )
            return self._submit(function, payload, UpdateReply, context)

        def GetStatus(self, request, context):
            return self._status(context)

        def WatchLogs(self, request, context):
            try:
                operation = self.operation_store.read()
            except KeyError:
                context.abort(
                    grpc.StatusCode.NOT_FOUND,
                    "No firmware operation has been accepted",
                )
            if operation.get("state") != "running":
                return
            subscriber = self.log_hub.subscribe()
            try:
                while context.is_active():
                    try:
                        entry = subscriber.get(timeout=1)
                    except queue.Empty:
                        continue
                    if entry is self.log_hub._CLOSED:
                        return
                    yield WatchLogsReply(message=entry["message"])
            finally:
                self.log_hub.unsubscribe(subscriber)

        def Rollback(self, request, context):
            return self._submit(
                lambda progress: rollback_firmware(progress=progress),
                "rollback", RollbackReply, context)

    socket_file = Path(socket_path)
    socket_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        socket_file.unlink()
    except FileNotFoundError:
        pass

    server = grpc.server(
        concurrent.futures.ThreadPoolExecutor(max_workers=4),
        options=(
            ("grpc.max_receive_message_length", max_firmware_size),
            ("grpc.max_send_message_length", max_firmware_size),
        ),
    )
    service = Service()
    add_FirmwareServicer_to_server(service, server)
    if server.add_insecure_port(f"unix://{socket_path}") == 0:
        raise RuntimeError("Unable to bind the Firmware gRPC socket")
    old_umask = os.umask(0o177)
    try:
        server.start()
        os.chmod(socket_file, 0o600)
    finally:
        os.umask(old_umask)
    try:
        server.wait_for_termination()
    finally:
        service.operations_executor.shutdown(wait=False, cancel_futures=True)
        server.stop(grace=0)
        try:
            socket_file.unlink()
        except FileNotFoundError:
            pass


if __name__ == '__main__':
    serve()
