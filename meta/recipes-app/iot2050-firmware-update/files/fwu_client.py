# SPDX-License-Identifier: MIT
"""Local transport shared by the command line and Cockpit clients."""

import grpc

from gRPC import iot2050_firmware_pb2 as pb
from gRPC.iot2050_firmware_pb2_grpc import FirmwareStub

__all__ = ['FirmwareStub', 'channel', 'pb', 'SOCKET', 'TARGETS', 'NAMES', 'MAX_FILE_SIZE',
           'RPC_TIMEOUT', 'INSPECT_TIMEOUT', 'OPERATION_TIMEOUT']

SOCKET = '/run/iot2050-firmware/firmware.sock'
TARGETS = {'system': pb.SYSTEM, 'controller': pb.EIO_CONTROLLER, 'module': pb.EIO_MODULE}
NAMES = {value: name for name, value in TARGETS.items()}
MAX_FILE_SIZE = 64 * 1024 * 1024
RPC_TIMEOUT = 10
# Module inspection can wait 15 s for systemctl and 10 s for the FUSE mount.
INSPECT_TIMEOUT = 30
OPERATION_TIMEOUT = 600


def channel():
    return grpc.insecure_channel('unix://' + SOCKET)
