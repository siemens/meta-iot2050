#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Root-only local IOT2050 firmware endpoint."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
import logging
import os
from pathlib import Path
import signal
import threading

import grpc

from fwu_client import SOCKET
from fwu_operations import Operations
from fwu_service import FirmwareService
from gRPC.iot2050_firmware_pb2_grpc import add_FirmwareServicer_to_server


def serve():
    logging.basicConfig(level=logging.INFO)
    os.umask(0o077)
    path = Path(SOCKET)
    path.parent.mkdir(exist_ok=True, parents=True)
    stopped = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())
    signal.signal(signal.SIGINT, lambda *_: stopped.set())
    with (path.parent / 'service.lock').open('a') as lock, ThreadPoolExecutor(6) as pool:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        operations = Operations('/var/lib/iot2050-firmware')
        server = grpc.server(pool)
        add_FirmwareServicer_to_server(FirmwareService(operations), server)
        path.unlink(missing_ok=True)
        if not server.add_insecure_port('unix://' + SOCKET):
            raise RuntimeError('Cannot bind firmware socket')
        path.chmod(0o600)
        server.start()
        try:
            stopped.wait()
        finally:
            server.stop(0).wait()
            pool.shutdown(wait=True)
            operations.close()
            path.unlink(missing_ok=True)


if __name__ == '__main__':
    serve()
