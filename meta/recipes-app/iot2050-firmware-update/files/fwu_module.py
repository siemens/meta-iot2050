# Copyright (c) Siemens AG, 2024-2026
# SPDX-License-Identifier: MIT
"""Host EIOFS access for SM signal modules."""

import os
from pathlib import Path
import subprocess
import time

from fwu_operations import UpdateFailed
from gRPC import iot2050_firmware_pb2 as pb

CONTROLLER = Path('/eiofs/controller')
DAEMON = '/usr/bin/iot2050-eiofsd'
SLOTS = range(1, 7)


def available():
    return CONTROLLER.is_dir() or os.access(DAEMON, os.X_OK)


def ensure_ready():
    if CONTROLLER.is_dir():
        return
    try:
        subprocess.run(['systemctl', 'start', 'iot2050-eiofsd.service'],
                       check=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpdateFailed('eiofs-unavailable', 'Could not start EIOFS') from exc
    # Type=simple may return before the FUSE mount is usable.
    deadline = time.monotonic() + 10
    while not CONTROLLER.is_dir():
        if time.monotonic() >= deadline:
            raise UpdateFailed('eiofs-unavailable', 'EIOFS did not become ready')
        time.sleep(0.1)


def inspect(slot):
    ensure_ready()
    slots = []
    for number in ([slot] if slot else SLOTS):
        directory = CONTROLLER / f'slot{number}'
        if not directory.is_dir():
            continue
        try:
            mlfb = (directory / 'article_number').read_text().strip()
            status = (directory / 'status').read_text().strip()
        except OSError:
            mlfb = status = ''
        slots.append(pb.Slot(slot=number, mlfb=mlfb, status=status,
                             available=mlfb == '6ES7 647-0CM00-1AA2' and
                             'configured: yes' in status.lower()))
    return slots


def update(slot, images, progress):
    progress('preparing-module', 'Waiting for EIOFS...')
    ensure_ready()
    directory = CONTROLLER / f'slot{slot}'
    if not directory.is_dir():
        raise UpdateFailed('slot-unavailable', 'Module slot is unavailable')
    # Even a B-only request must address fwb. For a pair always write A first.
    results = [pb.ComponentResult(component=chip) for chip in (pb.CHIP_A, pb.CHIP_B)
               if chip in images]
    for result in results:
        chip = 'A' if result.component == pb.CHIP_A else 'B'
        progress('flashing-module', f'Updating firmware {chip} ...')
        try:
            data = images[result.component].read_bytes()
            with (directory / f'fw{chip.lower()}').open('wb') as output:
                if output.write(data) != len(data):
                    raise OSError('Short module write')
        except OSError as error:
            result.state = pb.FAILED
            result.message = f'Failed to write firmware {chip}'
            raise UpdateFailed('module-update-failed', result.message, results) from error
        result.state = pb.SUCCEEDED
    return {'reboot_required': True, 'components': results}
