# Copyright (c) Siemens AG, 2026
#
# SPDX-License-Identifier: MIT

"""Shared local IPC endpoints for IOT2050 EIO-related services."""

EIO_RUNTIME_DIR = "/usr/lib/iot2050/eio"

EIO_API_SERVER_SOCKET = "/run/iot2050-eio/eio.sock"
iot2050_eio_api_server = "unix://" + EIO_API_SERVER_SOCKET

EVENT_API_SERVER_SOCKET = "/run/iot2050-event-record/event-record.sock"
iot2050_event_api_server = "unix://" + EVENT_API_SERVER_SOCKET
