# Copyright (c) Siemens AG, 2026
#
# SPDX-License-Identifier: MIT

"""Device identity displayed by Firmware Center."""

import re
import subprocess


def device_info():
    values = {}
    try:
        result = subprocess.run(
            ["/usr/bin/fw_printenv"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            for line in result.stdout.splitlines():
                key, separator, value = line.partition("=")
                if separator:
                    values[key.strip()] = value.strip()
    except OSError:
        pass

    os_release = {}
    try:
        with open("/etc/os-release", encoding="utf-8") as release:
            for line in release:
                key, separator, value = line.rstrip().partition("=")
                if separator:
                    os_release[key] = value.strip().strip('"')
    except OSError:
        pass

    return {
        "name": values.get("board_name"),
        "mlfb": values.get("mlfb"),
        "serial": values.get("board_serial"),
        "os_image_version": _version_label(
            os_release.get("BUILD_ID")
            or os_release.get("IMAGE_VERSION")
            or os_release.get("VERSION_ID")
        ),
        "firmware_version": _version_label(
            values.get("fw_version")
        ),
    }

def _version_label(value):
    if not value:
        return None
    # Device firmware values may carry an image release prefix such as
    # 2026.07-. Keep the actual version for both V-prefixed and numeric
    # internal versions.
    release_prefix = re.match(r"^\d{4}\.\d{2}-(.+)$", value)
    return release_prefix.group(1) if release_prefix else value
