#!/usr/bin/env python3
#
# Copyright (c) Siemens AG, 2023
#
# Authors:
#  Li Hua Qian <huqqian.li@siemens.com>
#
# SPDX-License-Identifier: MIT
#
import sys
import time
import textwrap
import subprocess
import logging
import grpc
sys.path.insert(0, '/usr/share/iot2050/fwu')
from fwu_client import FirmwareStub, INSPECT_TIMEOUT, channel, pb

logger = logging.getLogger(__name__)


def set_firmware_alert(active):
    with open('/sys/class/leds/status-led-green/brightness', 'w') as green_f, \
        open('/sys/class/leds/status-led-green/trigger', 'w') as green_blink_f, \
        open('/sys/class/leds/status-led-red/brightness', 'w') as red_f:
        green_blink_f.write('none' if active else 'timer')
        green_blink_f.flush()
        if active:
            green_f.write('255')
        red_f.write('255' if active else '0')
        green_f.flush()
        red_f.flush()


def broadcast_update_info(message):
    width = 72
    frame = '=' * width
    message = '\n  '.join(textwrap.wrap(message, width))
    prompt = f'''
  {frame}

  {message}
  
  {frame}

Hit the Enter Key to Exit:
    '''
    try:
        subprocess.run(["wall"], input=prompt, text=True, check=False)
    except OSError as error:
        logger.warning("Unable to broadcast FWU update information: %s", error)

def list_logged_in_users():
    """Return a list of (user, tty) for logged-in sessions.
    """  
    try:
        results = subprocess.run(["who"], capture_output=True, text=True, check=False)
        sessions = []
        for line in results.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 2:
                user, tty = parts[0], parts[1]
                sessions.append((user, tty))
        if sessions:
            return sessions
    except Exception:
        pass
    return []


def inspect_controller():
    with channel() as connection:
        return FirmwareStub(connection).Inspect(
            pb.InspectRequest(target=pb.EIO_CONTROLLER),
            timeout=INSPECT_TIMEOUT, wait_for_ready=True)


def do_fwu_check():
    """Preserve the status/message interface used by the EIO config CLI."""
    try:
        response = inspect_controller()
        return response.status_code, response.message
    except grpc.RpcError as error:
        return 2, error.details() or 'Firmware service unavailable'


def firmware_check():
    # Both systemd services may be running before their socket/mount is ready.
    # Let systemd retry transient failures without announcing a mismatch.
    alert = False
    try:
        response = inspect_controller()
        while response.status in ('update-available', 'corrupt'):
            if not alert:
                set_firmware_alert(True)
                alert = True
                last_sessions = set(list_logged_in_users())
            # Refresh the verdict before notifying a new login, and at least
            # once per minute while the LED is on.
            for _ in range(12):
                time.sleep(5)
                sessions = set(list_logged_in_users())
                new_sessions = sessions - last_sessions
                last_sessions = sessions
                if new_sessions:
                    break
            response = inspect_controller()
            if new_sessions and response.status in ('update-available', 'corrupt'):
                broadcast_update_info(response.message)
        if response.status == 'runtime-unavailable':
            logger.warning('EIOFS is not ready: %s', response.message)
            return 1
        if response.status != 'up-to-date':
            logger.warning('Controller firmware check unavailable: %s', response.message)
        return 0
    except grpc.RpcError as error:
        logger.warning('Cannot inspect controller firmware: %s', error.details())
        return 1
    finally:
        if alert:
            set_firmware_alert(False)

if __name__ == "__main__":
    sys.exit(firmware_check())
