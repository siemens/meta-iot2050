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
"""
To use this tool, an update package in <firmware-update-package>.tar.xz
format is needed.

The <firmware-update-package>.tar.xz should contain:
  - firmware.bin: The firmware to update, could be more than one.
  - update.conf.json: The update criteria.
  - u-boot-initial-env or the environment named by the selected firmware entry
  - firmware.bin.sig: Required by default except on PG1 and PG2 Basic

Example of update.conf.json:
{
    "firmware": [
        {
            "description": "IOT2050 PG1 Bootloader Release V01.01.01",
            "name": "iot2050-pg1-image-boot.bin",
            "version": "V01.01.01",
            "type": "uboot",
            "target_boards": [
                "SIMATIC IOT2050-BASIC",
                "SIMATIC IOT2050 Basic",
                "SIMATIC IOT2050-ADVANCED",
                "SIMATIC IOT2050 Advanced"
            ]
        },
        {
            "description": "IOT2050 PG2 Bootloader Release V01.01.01",
            "name": "iot2050-pg2-image-boot.bin",
            "version": "V01.01.01",
            "type": "uboot",
            "target_boards": [
                "SIMATIC IOT2050 Basic PG2",
                "SIMATIC IOT2050 Advanced PG2",
                "SIMATIC IOT2050 Advanced SM"
            ]
        },
    ],
    "target_os": [
        {
            "type": "[optional] Example Image",
            "key": "BUILD_ID",
            "min_version": "V01.01.01"
        },
        {
            "type": "[optional] Industrial OS",
            "key": "VERSION_ID",
            "min_version": "2.1.1"
        }
    ],
    "suggest_preserved_uboot_env": [
        "boot_targets"
    ]
}

There are one or more `firmware` node, each node represents one firmware file
in the tarball and its update control fields, such as which board and which OS
it could be updated upon.

To indicate which board or boards the firmware could be updated upon, use the
mandatory `target_boards` inside the `firmware` node. Possible target boards:
  - PG1 Basic:
      "SIMATIC IOT2050-BASIC", "SIMATIC IOT2050 Basic"
  - PG1 Advanced:
      "SIMATIC IOT2050-ADVANCED", "SIMATIC IOT2050 Advanced"
  - PG2 Basic:
      "SIMATIC IOT2050 Basic PG2"
  - PG2 Advanced:
      "SIMATIC IOT2050 Advanced PG2", "SIMATIC IOT2050 Advanced PG2 Rev"
  - M2 Variant:
      "SIMATIC IOT2050 Advanced M2", "SIMATIC IOT2050 Advanced M2 Rev"

To indicate which OS the firmware could be updated upon, use either the
`target_os` inside the `firmware` node as a local configuration, or use
a global `target_os` outside the `firmware` node as the global configuration.
If both exists, the local one will overwrite the global one.

Either global or local `target_os` is optional, if none exists, the updater
will not check against the OS information.

The `key` and `min_version` field within the `target_os` node will be compared
to the value from `/etc/os-release` on the board. The `key` matches exactly,
and the `min_version` matches the minimal version number.

There are one `suggest_preserved_uboot_env` node, this filed in this node
represent the env variable need to be preserved. there could be multiple
fileds in this node. Besides, there is a control parameter "-p" to add the
preserved list from cli, this would not use the preserved env variable in the
`suggest_preserved_uboot_env` node.
"""

import concurrent.futures
import datetime
import fcntl
import glob
import hashlib
import io
import json
import os
import queue
import re
import sys
import shutil
import stat
import struct
import subprocess
import tarfile
import tempfile
import traceback
from pathlib import Path
from abc import abstractmethod
from enum import Enum
from types import SimpleNamespace as Namespace
from packaging import version

# Import cryptography modules for signature verification
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.exceptions import InvalidSignature

from iot2050_firmware_global import (
    DEFAULT_FIRMWARE_DIR,
    DEFAULT_FIRMWARE_PATTERN,
    DEFAULT_MAX_FIRMWARE_SIZE,
    FIRMWARE_SOCKET_PATH,
)


def _updater_version():
    """Best-effort version of the installed firmware update package.

    The package is installed via dpkg, so query dpkg directly. Falls back to
    "unknown" when the version cannot be determined (e.g. running from a
    source tree without the package installed).
    """
    try:
        result = subprocess.run(
            ["dpkg-query", "-W", "-f=${Version}", "iot2050-firmware-update"],
            capture_output=True, text=True, check=True,
        )
        return result.stdout.strip() or "unknown"
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


__version__ = _updater_version()


def firmware_version_at_least(value: str | None,
                              minimum: str) -> bool:
    """Find a V-prefixed firmware version anywhere in a version string."""
    try:
        match = re.search(r"V\d+\.\d+\.\d+", value or "")
        return bool(match and version.parse(match[0]) >= version.parse(minimum))
    except version.InvalidVersion:
        return False


DEFAULT_ROLLBACK_DIR = os.path.join(
    os.environ.get("HOME") or os.path.expanduser("~"), ".rollback_fw"
)
DEFAULT_ROLLBACK_TAR = os.path.join(
    DEFAULT_ROLLBACK_DIR, "rollback_backup_fw.tar"
)


def resolve_rollback_path(backup_path=None):
    if isinstance(backup_path, (list, tuple)):
        backup_path = backup_path[0] if backup_path else None
    if not backup_path or os.path.abspath(str(backup_path)) == DEFAULT_ROLLBACK_DIR:
        return DEFAULT_ROLLBACK_TAR
    return os.path.join(str(backup_path), ".rollback_fw",
                        "rollback_backup_fw.tar")


def validate_backup_dir(backup_dir, allow_custom=False):
    """Validate an explicit backup root before using it as root."""
    if not backup_dir:
        return None
    if not allow_custom:
        raise ValueError("Custom backup paths are not accepted by this service")

    path = os.path.abspath(str(backup_dir))
    current = Path(path)
    while True:
        try:
            info = current.lstat()
        except FileNotFoundError:
            parent = current.parent
            if parent == current:
                break
            current = parent
            continue
        if stat.S_ISLNK(info.st_mode):
            raise ValueError("The backup path must not contain symbolic links")
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("The backup path must contain directories only")
        if info.st_uid != 0 or info.st_mode & 0o022:
            raise ValueError(
                "The explicit backup path must be root-owned and private"
            )
        parent = current.parent
        if parent == current:
            break
        current = parent
    return path

class ErrorCode(Enum):
    """The ErrorCode class describes the return codes"""
    SUCCESS = 0
    ROLLBACK_SUCCESS = 1
    INVALID_ARG = 2
    BACKUP_FAILED = 3
    ROLLBACK_FAILED = 4
    FLASHING_FAILED = 5
    CANCELED = 6
    INVALID_FIRMWARE = 7
    FAILED = 8
    MISSING_SIGNATURE = 9
    MISSING_PUBLIC_KEY = 10
    BAD_SIGNATURE = 11

class UpgradeError(Exception):
    def __init__(self, ErrorInfo, code=ErrorCode.FAILED.value):
        super().__init__(self)
        self.err = ErrorInfo
        self.code = code

    def __str__(self):
        return self.err

class Firmware():
    """The Firmware class represents flash base operations for all flashes"""
    def __init__(self, firmware):
        if not isinstance(firmware, io.IOBase):
            raise UpgradeError("TypeError: firmware must be a file-like object!")
        self.firmware = firmware

    def __del__(self):
        if hasattr(self, 'firmware'):
            self.firmware.close()
            del self.firmware

    @abstractmethod
    def write(self):
        """An Firmware can be written to flash"""

    @abstractmethod
    def read(self):
        """An Firmware can be read out from flash"""

class MtdDevice():
    def __get_path_type_value(self, path):
        """get the path value"""
        try:
            with open(path, "r") as f:
                return f.read()
        except IOError as e:
            raise UpgradeError("Reading {} failed: {}".format(path, e.strerror))

    def __erase(self, dev, start, nbytes):
        """This function erases flash sectors
        @dev: flash device file descriptor
        @start: start address
        @nbytes: number of bytes to erase
        """
        MEMERASE = 0x40084d02

        ioctl_data = struct.pack('II', start, nbytes)

        try:
            fcntl.ioctl(dev, MEMERASE, ioctl_data)
        except IOError:
            raise UpgradeError("Flash erasing failed")

    def get_mtd_info(self, mtd_num):
        """The uboot ops can get all mtd infos of uboot"""
        ospi_dev_path = "/sys/bus/platform/devices/47040000.spi"
        if os.path.exists(ospi_dev_path + "/spi_master"):
            # kernel 5.9 and later
            spi_dev = os.listdir(ospi_dev_path + "/spi_master")[0]
            mtd_base_path = "{}/spi_master/{}/{}.0/mtd".format(
                ospi_dev_path, spi_dev, spi_dev
            )
        else:
            # kernel 5.8 and earlier
            mtd_base_path = "{}/mtd".format(ospi_dev_path)

        mtd_sys_path = "{}/mtd{}".format(mtd_base_path, mtd_num)
        mtd_name_path = "{}/name".format(mtd_sys_path)
        mtd_size_path = "{}/size".format(mtd_sys_path)
        mtd_erasesize_path = "{}/erasesize".format(mtd_sys_path)

        mtd_dev_path = "/dev/mtd{}".format(mtd_num)
        try:
            mtd_size = int(self.__get_path_type_value(mtd_size_path))
            mtd_erasesize = int(self.__get_path_type_value(mtd_erasesize_path))
            mtd_name = self.__get_path_type_value(mtd_name_path).strip()
        except UpgradeError as e:
            raise UpgradeError(e.err)

        return mtd_dev_path, mtd_size, mtd_erasesize, mtd_name

    def write(self, mtd_dev_path, mtd_size, mtd_erasesize,
                      file_obj, file_size):
        mtd_dev = None
        mtd_pos = 0
        try:
            mtd_dev = os.open(mtd_dev_path, os.O_SYNC | os.O_RDWR)

            while mtd_pos < mtd_size and file_size > 0:
                mtd_content = os.read(mtd_dev, mtd_erasesize)
                firmware_content = file_obj.read(mtd_erasesize)
                padsize = mtd_erasesize - len(firmware_content)
                firmware_content += bytearray([0xff] * padsize)

                if not mtd_content == firmware_content:
                    self.__erase(mtd_dev, mtd_pos, mtd_erasesize)
                    os.lseek(mtd_dev, mtd_pos, os.SEEK_SET)
                    os.write(mtd_dev, firmware_content)

                mtd_pos += mtd_erasesize
                file_size -= mtd_erasesize
        except IOError as e:
            raise UpgradeError("Opening {} failed: {}".format(mtd_dev_path,
                               e.strerror))
        except UpgradeError as e:
            raise UpgradeError(e.err)
        finally:
            if mtd_dev is not None:
                try:
                    os.close(mtd_dev)
                except OSError:
                    pass

        return file_size

    def read(self, mtd_dev_path, mtd_size, mtd_erasesize,
                file_size):
        mtd_in_memory = b''

        try:
            mtd_dev = os.open(mtd_dev_path, os.O_SYNC | os.O_RDONLY)
        except IOError as e:
            raise UpgradeError("Opening {} failed: {}"
                               "".format(mtd_dev_path, e.strerror))

        mtd_pos = 0
        try:
            while mtd_pos < mtd_size and file_size > 0:
                mtd_content = os.read(mtd_dev, mtd_erasesize)
                mtd_pos += mtd_erasesize
                file_size -= mtd_erasesize
                mtd_in_memory += mtd_content
        finally:
            try:
                os.close(mtd_dev)
            except OSError:
                pass

        return mtd_in_memory

    def get_mtd_offset(self, mtd_num):
        """Return flash start offset of /dev/mtd{mtd_num}."""
        return sum(self.get_mtd_info(i)[1] for i in range(mtd_num))

    def get_write_target(self, mtd_num, offset=None, write_len=None):
        """Return MTD partition metadata and erase-aligned write range.

        MtdDevice.write() erases and writes whole erase blocks, so partial
        writes are rounded up to mtd_erasesize (clamped to the partition end).
        """
        if offset is None:
            offset = self.get_mtd_offset(mtd_num)
        _, mtd_size, mtd_erasesize, mtd_name = self.get_mtd_info(mtd_num)
        if write_len is None:
            aligned_len = mtd_size
        else:
            clamped = min(write_len, mtd_size)
            aligned_len = min(
                mtd_size,
                ((clamped + mtd_erasesize - 1) // mtd_erasesize) * mtd_erasesize,
            )
        return {
            "mtd": f"mtd{mtd_num}",
            "name": mtd_name,
            "offset": offset,
            "size": mtd_size,
            "write_start": offset,
            "write_end": offset + aligned_len,
        }


class FlashWriteProtectGuard():
    """Temporarily unlock locked WPS=1 flash blocks around firmware writes.

    Saves a pre-unlock snapshot in /run so a process killed mid-update
    (without rebooting) still restores the original lock state on retry.
    """
    SYSFS_DIR = "/sys/kernel/iot2050_flash_wp"
    MODULE_NAME = "iot2050_flash_wp"
    LOCKED_MAP_PATH = "/run/iot2050-fwu-wp-map.json"

    def __init__(self, targets, map_path=None):
        self.targets = self._dedupe_targets(targets)
        self.target_ranges = self._merge_ranges(
            (t["write_start"], t["write_end"]) for t in self.targets
        )
        self.map_path = map_path or self.LOCKED_MAP_PATH
        self.restore_ranges = []
        self._has_map = False

    @staticmethod
    def _dedupe_targets(targets):
        """Deduplicate MTD partition targets and sort by flash offset.

        BootloaderFirmware and EnvFirmware both touch env / env.backup
        partitions; merge duplicate MTD entries so the locked map snapshot
        lists each partition once in ascending offset order.
        """
        by_mtd = {}
        for item in targets:
            cur = by_mtd.get(item["mtd"])
            if cur is None:
                by_mtd[item["mtd"]] = dict(item)
            else:
                cur["write_start"] = min(cur["write_start"], item["write_start"])
                cur["write_end"] = max(cur["write_end"], item["write_end"])
        return sorted(by_mtd.values(), key=lambda t: t["offset"])

    @staticmethod
    def _merge_ranges(ranges):
        """Sort and coalesce overlapping or adjacent [start, end) ranges."""
        valid = sorted((s, e) for s, e in ranges if e > s)
        merged = []
        for start, end in valid:
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        return merged

    @classmethod
    def _intersect_ranges(cls, ranges_a, ranges_b):
        """Return merged intersections between two lists of [start, end) ranges."""
        return cls._merge_ranges(
            (max(a0, b0), min(a1, b1))
            for a0, a1 in ranges_a
            for b0, b1 in ranges_b
            if max(a0, b0) < min(a1, b1)
        )

    @staticmethod
    def _to_hex_ranges(ranges):
        return [[f"0x{s:x}", f"0x{e:x}"] for s, e in ranges]

    @classmethod
    def _from_hex_ranges(cls, raw_ranges):
        if not isinstance(raw_ranges, list):
            return []
        return cls._merge_ranges(
            (int(pair[0], 0) if isinstance(pair[0], str) else int(pair[0]),
             int(pair[1], 0) if isinstance(pair[1], str) else int(pair[1]))
            for pair in raw_ranges
            if isinstance(pair, (list, tuple)) and len(pair) == 2
        )

    def _read_sysfs(self, name):
        with open(os.path.join(self.SYSFS_DIR, name), "r", encoding="utf-8") as f:
            return f.read()

    def _write_sysfs(self, name, value):
        with open(os.path.join(self.SYSFS_DIR, name), "w", encoding="utf-8") as f:
            f.write(value)

    def _ensure_sysfs(self):
        """Ensure the WP sysfs interface exists, loading the module if needed."""
        if os.path.isdir(self.SYSFS_DIR):
            return True
        try:
            subprocess.run(
                ["modprobe", self.MODULE_NAME],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            return False
        return os.path.isdir(self.SYSFS_DIR)

    def _read_locked_ranges(self):
        """Parse '<offset> <len>' lines from block_locked into [start, end) tuples."""
        ranges = []
        for line in self._read_sysfs("block_locked").splitlines():
            parts = line.split()
            if len(parts) == 2:
                off, length = int(parts[0], 0), int(parts[1], 0)
                ranges.append((off, off + length))
        return self._merge_ranges(ranges)

    def _save_locked_map(self, payload):
        """Atomically persist the locked map JSON with root-only permissions."""
        parent = os.path.dirname(self.map_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp_path = f"{self.map_path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, self.map_path)
        self._has_map = True

    def _prepare_locked_map(self, locked_ranges, hw_overlap):
        """Load an existing crash-recovery map or snapshot the current state.

        If a map already exists from an interrupted update, preserve its
        original restore_ranges instead of overwriting it with the currently
        unlocked hardware state.
        """
        if os.path.exists(self.map_path):
            print(f"Found existing flash WP locked map {self.map_path}; reusing saved state")
            with open(self.map_path, "r", encoding="utf-8") as f:
                saved_map = json.load(f)
            saved_ranges = self._from_hex_ranges(saved_map.get("restore_ranges", []))
            self.restore_ranges = self._merge_ranges(saved_ranges + hw_overlap)
            self._has_map = True
            if self.restore_ranges != saved_ranges:
                saved_map["restore_ranges"] = self._to_hex_ranges(self.restore_ranges)
                self._save_locked_map(saved_map)
            return

        if not hw_overlap:
            return

        self.restore_ranges = hw_overlap
        partitions = [
            {
                "mtd": t["mtd"],
                "name": t["name"],
                "offset": f"0x{t['offset']:x}",
                "size": f"0x{t['size']:x}",
                "locked_ranges": self._to_hex_ranges(
                    self._intersect_ranges(locked_ranges, [(t["offset"], t["offset"] + t["size"])])
                ),
            }
            for t in self.targets
        ]
        self._save_locked_map({
            "wps": 1,
            "partitions": partitions,
            "restore_ranges": self._to_hex_ranges(self.restore_ranges),
        })
        print(f"Saved flash WP locked map to {self.map_path}")

    def _restore_locks(self):
        """Re-lock all saved ranges and remove the map file only if all succeed."""
        errors = []
        for start, end in self.restore_ranges:
            print(f"Re-locking flash range [0x{start:x}, 0x{end:x})")
            try:
                self._write_sysfs("block_lock", f"0x{start:x} 0x{end - start:x}\n")
            except OSError as e:
                errors.append(f"[0x{start:x}, 0x{end:x}): {e}")

        if not errors:
            self.restore_ranges = []
            if self._has_map:
                try:
                    os.remove(self.map_path)
                except FileNotFoundError:
                    pass
                except OSError as e:
                    print(f"Warning: failed to remove {self.map_path}: {e}")
                self._has_map = False
        return errors

    def __enter__(self):
        if not self.target_ranges:
            return self
        if not self._ensure_sysfs():
            print(f"Flash WP sysfs {self.SYSFS_DIR} not available; proceeding without WP unlock")
            return self

        try:
            wps = self._read_sysfs("wps").strip()
            if wps != "1":
                print(f"Flash WPS is disabled (WPS={wps}); no block unlock needed")
                return self

            locked_ranges = self._read_locked_ranges()
            hw_overlap = self._intersect_ranges(locked_ranges, self.target_ranges)
            self._prepare_locked_map(locked_ranges, hw_overlap)
            if not self.restore_ranges:
                print("Flash WPS=1, no locked blocks overlap target update range")
                return self

            for start, end in hw_overlap:
                print(f"Unlocking flash range [0x{start:x}, 0x{end:x}) before firmware update")
                self._write_sysfs("block_unlock", f"0x{start:x} 0x{end - start:x}\n")
        except (OSError, TypeError, ValueError, json.JSONDecodeError) as e:
            relock_errors = self._restore_locks() if self.restore_ranges else []
            if relock_errors:
                print(f"Warning: failed to re-lock after unlock error: {'; '.join(relock_errors)}")
            raise UpgradeError(f"Flash WP unlock failed: {e}", ErrorCode.FLASHING_FAILED.value)

        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if not self.restore_ranges:
            return False
        errors = self._restore_locks()
        if errors:
            msg = f"Failed to re-lock flash WP ranges: {'; '.join(errors)}"
            if exc_type is None:
                raise UpgradeError(msg, ErrorCode.FLASHING_FAILED.value)
            print(f"ERROR: {msg}")
        return False


class BootloaderFirmware(Firmware):
    """The Bootloader Firmware class represents uboot flash operations"""
    # Fixed OSPI region used for update, readback and rollback.
    IMAGE_SIZE = 0x8C0000

    def __init__(self, firmware):
        super().__init__(firmware)
        self.mtd_device = MtdDevice()

    def get_flash_write_targets(self):
        """Return MTD partition targets and aligned flash write ranges."""
        self.firmware.seek(0, os.SEEK_END)
        remaining = self.firmware.tell()
        self.firmware.seek(0)

        targets = []
        offset = 0
        mtd_num = 0
        while remaining > 0:
            target = self.mtd_device.get_write_target(
                mtd_num, offset=offset, write_len=remaining
            )
            targets.append(target)
            offset += target["size"]
            remaining -= target["size"]
            mtd_num += 1
        return targets

    def write(self):
        """The uboot ops can write contents to uboot flash"""
        mtd_num = 0

        self.firmware.seek(0)
        self.firmware.seek(0, os.SEEK_END)
        firmware_size = self.firmware.tell()
        self.firmware.seek(0)

        while True:
            if firmware_size <= 0:
                break

            try:
                mtd_dev_path, mtd_size, mtd_erasesize, mtd_name = \
                    self.mtd_device.get_mtd_info(mtd_num)
                firmware_size = self.mtd_device.write(
                    mtd_dev_path, mtd_size, mtd_erasesize,
                    self.firmware, firmware_size
                )
            except UpgradeError as e:
                raise UpgradeError("BootloaderFirmware: {}".format(e.err))

            mtd_num += 1

    def read(self, firmware_len=IMAGE_SIZE):
        mtd_in_memory = b''
        mtd_num = 0
        while True:
            if firmware_len <= 0:
                break

            try:
                mtd_dev_path, mtd_size, mtd_erasesize, mtd_name = \
                    self.mtd_device.get_mtd_info(mtd_num)

                mtd_in_memory += self.mtd_device.read(mtd_dev_path,
                                                      mtd_size,
                                                      mtd_erasesize,
                                                      firmware_len)
            except UpgradeError as e:
                raise UpgradeError("BootloaderFirmware: {}".format(e.err))

            firmware_len -= mtd_size
            mtd_num += 1

        return mtd_in_memory

class EnvFirmware(Firmware):
    """The EnvFirmware class represents env partition operations"""
    def __init__(self, firmware_path, firmware):
        super().__init__(firmware)
        self.firmware_path = firmware_path
        self.mtd_device = MtdDevice()

        mtd_num = 0
        self.env_mtd_num = None
        self.env_bk_mtd_num = None
        # mtd_device is typically less than 20, if one mtd device can't be
        # located in 20 rounds, jump out the loop.
        for mtd_num in range(20):
            try:
                mtd_dev_path, mtd_size, mtd_erasesize, mtd_name = \
                    self.mtd_device.get_mtd_info(mtd_num)
            except UpgradeError as e:
                raise UpgradeError("EnvFirmware: {}".format(e.err))

            if "env" == mtd_name:
                self.env_mtd_num = mtd_num
            if "env.backup" == mtd_name:
                self.env_bk_mtd_num = mtd_num

            if (self.env_mtd_num is not None and
                    self.env_bk_mtd_num is not None):
                break
        else:
            raise UpgradeError("EnvFirmware: No env partition found")

    def get_flash_write_targets(self):
        """Return MTD partition targets for env and env.backup partitions."""
        return [
            self.mtd_device.get_write_target(mtd_num)
            for mtd_num in (self.env_mtd_num, self.env_bk_mtd_num)
        ]

    def write(self):
        """A env firmware can write contents to the env partition"""
        with tempfile.NamedTemporaryFile() as env_default_binary:
            for mtd_num in self.env_mtd_num, self.env_bk_mtd_num:
                try:
                    mtd_dev_path, mtd_size, mtd_erasesize, mtd_name = \
                        self.mtd_device.get_mtd_info(mtd_num)
                    subprocess.run(
                        [
                            'mkenvimage', '-s', str(mtd_size), '-r',
                            '-o', env_default_binary.name, self.firmware_path,
                        ],
                        check=True,
                    )
                    with open(env_default_binary.name, "rb") as env_binary:
                        firmware_content = env_binary.read()
                    firmware_size = len(firmware_content)
                    if self.firmware and not self.firmware.closed:
                        self.firmware.close()
                    self.firmware = io.BytesIO(firmware_content)
                    self.firmware.seek(0)
                    firmware_size = self.mtd_device.write(
                        mtd_dev_path, mtd_size, mtd_erasesize,
                        self.firmware, firmware_size
                    )
                    self.firmware.seek(0)
                    if firmware_size > 0:
                        raise UpgradeError("Write env failed")
                except subprocess.CalledProcessError as error:
                    print(error.stdout)
                    raise UpgradeError("EnvFirmware: Run mkenvimage failed")
                except UpgradeError as e:
                    raise UpgradeError("EnvFirmware: {}".format(e.err))

    def read(self):
        """A env firmware can read contents from the env partition"""
        mtd_in_memory = b''
        try:
            mtd_dev_path, mtd_size, mtd_erasesize, mtd_name = \
                self.mtd_device.get_mtd_info(self.env_mtd_num)

            if "env" == mtd_name:
                mtd_in_memory = self.mtd_device.read(mtd_dev_path,
                                                     mtd_size,
                                                     mtd_erasesize,
                                                     mtd_size)
        except UpgradeError as e:
            raise UpgradeError("EnvFirmware: {}".format(e.err))

        return mtd_in_memory

class ForceUpdate():
    def __init__(self, interactor, firmware, firmware_type="uboot"):
        self.firmware = firmware
        self.firmware_type = firmware_type
        self.interactor = interactor

        if self.firmware_type == "uboot":
            try:
                self.firmware_obj = BootloaderFirmware(self.firmware)
            except UpgradeError as e:
                raise UpgradeError(e.err, ErrorCode.INVALID_FIRMWARE.value)
        else:
            raise UpgradeError("Unsupported firmware type!", ErrorCode.INVALID_FIRMWARE.value)

    def update(self):
        print("===================================================")
        print("IOT2050 firmware update started - DO NOT INTERRUPT!")
        print("===================================================")

        targets = self.firmware_obj.get_flash_write_targets()
        with FlashWriteProtectGuard(targets):
            self.interactor.progress_bar(info="Updating {}".format(self.firmware_type))
            self.firmware_obj.write()

            firmware_md5 = hashlib.md5()
            self.firmware.seek(0)
            firmware_md5.update(self.firmware.read())

            read_out_md5  = hashlib.md5()
            read_out_md5.update(self.firmware_obj.read())
            self.interactor.progress_bar(start=False)

            if firmware_md5.hexdigest() != read_out_md5.hexdigest():
                raise UpgradeError("Firmware digest verification failed",
                   ErrorCode.FLASHING_FAILED.value)


class FirmwareUpdate():
    """
    The FirmwareUpdate models the firmware updating behavior for all IOT2050
    firmware update.
    """
    def __init__(self, tarball, backup_path, interactor,
                rollback=False, reset=False, verify_package=False):
        self.rollback_fw_tar = resolve_rollback_path(backup_path)
        self.back_fw_path = os.path.dirname(self.rollback_fw_tar)
        self.interactor = interactor
        self.verify_package = verify_package
        self._rollback_input = None
        try:
            if rollback:
                if not os.path.exists(self.rollback_fw_tar) or \
                   not tarfile.is_tarfile(self.rollback_fw_tar):
                    raise UpgradeError("No rollback firmware exists",
                                       ErrorCode.ROLLBACK_FAILED.value)
                tarball = open(self.rollback_fw_tar, "rb")
                self._rollback_input = tarball
                self.tarball = FirmwareTarball(tarball, interactor, None, False)
            else:
                self.tarball = tarball

            self.firmwares = {}
            for firmware_type in self.tarball.FIRMWARE_TYPES:
                if firmware_type ==  self.tarball.FIRMWARE_TYPES[0]:
                    name = self.tarball.get_file_name(firmware_type)
                    self.firmwares[firmware_type] = BootloaderFirmware(
                        self.tarball.get_file(name)
                    )
                elif firmware_type ==  self.tarball.FIRMWARE_TYPES[1]:
                    if rollback:
                        # BootloaderFirmware backs up the raw OSPI region,
                        # including both environment partitions. Do not
                        # regenerate the environment during rollback: that
                        # would replace the backed-up boot flow with one
                        # assembled for the target firmware.
                        continue
                    if not reset:
                        env_list = self.tarball.get_preserved_uboot_env()
                        env_path, env_binary = \
                            self.tarball.generate_env_firmware(env_list)
                        self.firmwares[firmware_type] = \
                            EnvFirmware(env_path, env_binary)
                    else:
                        name = self.tarball.get_file_name(firmware_type)
                        self.firmwares[firmware_type] = EnvFirmware(
                            self.tarball.get_file_path(name), self.tarball.get_file(name)
                        )
                elif firmware_type ==  self.tarball.FIRMWARE_TYPES[2]:
                    self.firmwares[firmware_type] = \
                        Firmware(self.tarball.get_file(self.tarball.CONF_JSON))
        except UpgradeError as e:
            raise UpgradeError(e.err, e.code)


    def close(self):
        """Release package files deterministically after a manager task."""
        for firmware in getattr(self, "firmwares", {}).values():
            file_object = getattr(firmware, "firmware", None)
            if file_object and not file_object.closed:
                file_object.close()
        if self._rollback_input and not self._rollback_input.closed:
            self._rollback_input.close()

    def backup(self):
        """Backup the original firmware from flash"""
        print("\nFirmware backup started")
        temporary_path = None
        try:
            os.makedirs(self.back_fw_path, mode=0o700, exist_ok=True)
            os.chmod(self.back_fw_path, 0o700)
            temporary_file = tempfile.NamedTemporaryFile(
                prefix=".rollback_backup_fw.",
                suffix=".tmp",
                dir=self.back_fw_path,
                delete=False,
            )
            temporary_path = temporary_file.name
            temporary_file.close()

            self.interactor.progress_bar(info="Backing up")
            with open(
                "/usr/share/iot2050/fwu/update.conf.json", "r", encoding="utf-8"
            ) as template_file:
                tmpl_json = json.load(template_file)
            for firmware_type in self.firmwares:
                md5_digest = []
                if self.tarball.FIRMWARE_TYPES[0] == firmware_type:
                    i = 0
                    while i < 2:
                        file_content = self.firmwares[firmware_type].read()
                        md5_digest.append(self.__get_md5_digest(file_content))
                        i += 1
                    fw_name = tmpl_json['firmware'][0]['name']
                elif self.tarball.FIRMWARE_TYPES[1] == firmware_type:
                    # Keep the backup layout independent of per-image names.
                    fw_name = self.tarball.UBOOT_ENV_FILE
                    file = self.firmwares[firmware_type].firmware
                    file.seek(0)
                    file_content = file.read()
                elif self.tarball.FIRMWARE_TYPES[2] == firmware_type:
                    fw_name = self.tarball.CONF_JSON
                    with open("/sys/firmware/devicetree/base/model", "r") as model_f:
                        target_board = model_f.read().replace("\u0000", "")
                    tmpl_json['firmware'][0]['target_boards'] = target_board
                    file_content = bytes(json.dumps(tmpl_json, indent=4), "utf8")
                else:
                    raise UpgradeError("Wrong Firmware Type!")

                if len(md5_digest) > 0 and md5_digest[0] != md5_digest[1]:
                    raise UpgradeError("Firmware backup failed")

                info = tarfile.TarInfo(fw_name)
                info.size = len(file_content)

                if firmware_type == self.tarball.FIRMWARE_TYPES[0]:
                    with tarfile.TarFile(temporary_path, 'w') as tar:
                        tar.addfile(info, io.BytesIO(file_content))
                else:
                    with tarfile.TarFile(temporary_path, 'a') as tar:
                        tar.addfile(info, io.BytesIO(file_content))
            os.chmod(temporary_path, 0o600)
            os.replace(temporary_path, self.rollback_fw_tar)
            temporary_path = None
            digest = hashlib.sha256()
            with open(self.rollback_fw_tar, "rb") as backup_file:
                for chunk in iter(lambda: backup_file.read(1024 * 1024), b""):
                    digest.update(chunk)
            metadata = {
                "path": self.rollback_fw_tar,
                "size": os.path.getsize(self.rollback_fw_tar),
                "sha256": digest.hexdigest(),
                "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "updater_version": __version__,
            }
            metadata_path = self.rollback_fw_tar + ".json"
            metadata_tmp = metadata_path + ".tmp"
            with open(metadata_tmp, "w", encoding="utf-8") as metadata_file:
                json.dump(metadata, metadata_file, separators=(",", ":"), sort_keys=True)
                metadata_file.flush()
                os.fsync(metadata_file.fileno())
            os.chmod(metadata_tmp, 0o600)
            os.replace(metadata_tmp, metadata_path)
            self.interactor.progress_bar(start=False)
        except (OSError, UpgradeError) as e:
            if temporary_path:
                try:
                    os.remove(temporary_path)
                except OSError:
                    pass
            self.interactor.progress_bar(start=False)
            message = e.err if isinstance(e, UpgradeError) else str(e)
            raise UpgradeError(message, ErrorCode.BACKUP_FAILED.value)
        print("Firmware backup ended\n")

    def update(self):
        """Update the firmware to the specified flash"""
        print("===================================================")
        print("IOT2050 firmware update started - DO NOT INTERRUPT!")
        print("===================================================")

        try:
            # Perform signature verification before starting the actual flashing
            if self.verify_package:
                self.interactor.report(
                    "verifying-signature", "Verifying firmware signatures..."
                )
                print("Verifying firmware signatures...")
                # The primary firmware (uboot) is the one to be signed
                name = self.tarball.get_file_name(self.tarball.FIRMWARE_TYPES[0])
                if not name:
                    raise UpgradeError("Could not determine primary firmware name for signature verification.",
                                       ErrorCode.INVALID_FIRMWARE.value)
                if self.tarball.verify_firmware_signature(name):
                    self.interactor.report(
                        "signature-verified", f"Signature for {name} verified successfully."
                    )
                else:
                    self.interactor.report(
                        "signature-skipped",
                        f"No signature for {name}. This board allows unsigned firmware."
                    )

            updatable_types = [
                fw_type for fw_type in self.firmwares
                if fw_type != self.tarball.FIRMWARE_TYPES[2]
            ]
            targets = [
                target
                for fw_type in updatable_types
                for target in self.firmwares[fw_type].get_flash_write_targets()
            ]

            with FlashWriteProtectGuard(targets):
                for firmware_type in updatable_types:
                    self.interactor.progress_bar(info="Updating {}".format(firmware_type))

                    self.firmwares[firmware_type].write()

                    self.firmwares[firmware_type].firmware.seek(0)
                    content = self.firmwares[firmware_type].firmware.read()
                    firmware_md5 = self.__get_md5_digest(content)

                    content = self.firmwares[firmware_type].read()
                    read_out_md5 = self.__get_md5_digest(content)
                    self.interactor.progress_bar(start=False)

                    if firmware_md5 != read_out_md5:
                        raise UpgradeError("Firmware digest verification failed")
        except UpgradeError as e:
            self.interactor.progress_bar(start=False)
            raise UpgradeError(e.err, e.code)

    def __get_md5_digest(self, content):
        """Verify the update integrity"""
        md5 = hashlib.md5()

        md5.update(content)

        return md5.hexdigest()

class FirmwareTarball(object):
    """A FirmwareTarball models a upgrade package in specified format"""

    CONF_JSON = 'update.conf.json'
    UBOOT_ENV_FILE = 'u-boot-initial-env'
    FIRMWARE_SIG_EXT = '.sig'
    PUBLIC_KEY_PATH = '/usr/share/iot2050/fwu/public.key'
    SECURITY_ENV_MIN_VERSION = 'V01.07.01'
    MEMBER_NAME_RE = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.+-]*')
    # Boards without secure boot hardware support may use unsigned firmware images.
    UNSIGNED_ALLOWED_BOARDS = frozenset({
        'SIMATIC IOT2050-BASIC',
        'SIMATIC IOT2050 Basic',
        'SIMATIC IOT2050-ADVANCED',
        'SIMATIC IOT2050 Advanced',
        'SIMATIC IOT2050 Basic PG2',
    })

    # "env" must be after "uboot" because uboot update will overwrite env
    # partition
    FIRMWARE_TYPES = [
        "uboot",
        "env",
        "conf"
    ]

    # These limits prevent a small uploaded archive from expanding until it
    # exhausts the root filesystem. The largest firmware image is 16 MiB, so
    # 64 MiB leaves headroom while still bounding the extraction.
    MAX_MEMBERS = 128
    MAX_EXTRACTED_SIZE = 64 * 1024 * 1024

    def __init__(self, firmware_tarball, interactor, env_list,
                 verify_package=False):
        self.interactor = interactor
        self.firmware_tarball = firmware_tarball
        self.env_list = env_list
        self.verify_package = verify_package

        # A private per-package directory makes the verified files immutable to
        # unprivileged users for the lifetime of the update operation.
        self._temporary_directory = tempfile.TemporaryDirectory(
            prefix="iot2050-firmware-update-"
        )
        self.extract_path = self._temporary_directory.name
        self.firmware_tarball.seek(0)
        self.extracted_files = []
        try:
            self.__extract_safely()
        except (tarfile.TarError, EOFError, OSError) as error:
            self.close()
            raise UpgradeError(
                "Cannot read firmware update package",
                ErrorCode.INVALID_FIRMWARE.value,
            ) from error
        except Exception:
            self.close()
            raise

        self._board_info = BoardInfo()
        print("Current board: {}".format(self._board_info.board_name))

        # Parse the update configuration from the json file within the tarball
        # Deserialize the json file to an object so that we can use dot operator
        # to access the fields.
        try:
            with self.get_file(self.CONF_JSON) as config:
                self._jsonobj = json.load(config, object_hook=lambda d: Namespace(**d))
        except ValueError:
            raise UpgradeError("Decoding JSON has failed")

        self.firmware_names = dict.fromkeys(self.FIRMWARE_TYPES)

    def __extract_safely(self):
        """Extract regular files without trusting tar paths or link metadata."""
        total_size = 0
        with tarfile.open(fileobj=self.firmware_tarball) as archive:
            members = archive.getmembers()
            if len(members) > self.MAX_MEMBERS:
                raise UpgradeError(
                    "Firmware package contains too many files",
                    ErrorCode.INVALID_FIRMWARE.value,
                )
            for member in members:
                normalized_name = member.name.removeprefix("./")
                # Update packages are intentionally flat. Rejecting all other
                # entry types also excludes symlinks, hardlinks and devices.
                if not member.isfile() or normalized_name != os.path.basename(normalized_name):
                    raise UpgradeError(
                        f"Unsafe firmware package member: {member.name}",
                        ErrorCode.INVALID_FIRMWARE.value,
                    )
                if normalized_name in ("", ".", "..") or "\0" in normalized_name:
                    raise UpgradeError(
                        "Invalid firmware package member name",
                        ErrorCode.INVALID_FIRMWARE.value,
                    )
                total_size += member.size
                if total_size > self.MAX_EXTRACTED_SIZE:
                    raise UpgradeError(
                        "Firmware package expands beyond the size limit",
                        ErrorCode.INVALID_FIRMWARE.value,
                    )
                source = archive.extractfile(member)
                if source is None:
                    raise UpgradeError(
                        f"Cannot read firmware package member: {member.name}",
                        ErrorCode.INVALID_FIRMWARE.value,
                    )
                destination = os.path.join(self.extract_path, normalized_name)
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
                if hasattr(os, "O_NOFOLLOW"):
                    flags |= os.O_NOFOLLOW
                destination_fd = os.open(destination, flags, 0o600)
                try:
                    with source, os.fdopen(destination_fd, "wb") as output:
                        shutil.copyfileobj(source, output)
                except Exception:
                    try:
                        os.close(destination_fd)
                    except OSError:
                        pass
                    raise
                self.extracted_files.append(destination)

    def close(self):
        temporary_directory = getattr(self, "_temporary_directory", None)
        if temporary_directory is not None:
            temporary_directory.cleanup()
            self._temporary_directory = None
        self.extracted_files = []

    def __del__(self):
        self.close()

    def __check_os(self, target_os, os_info) -> bool:
        for tos in target_os:
            try:
                current_version = version.parse(os_info[tos.key])
                required_version = version.parse(tos.min_version)
                if current_version >= required_version:
                    return True
            except version.InvalidVersion:
                if tos.key in os_info and os_info[tos.key] >= (tos.min_version):
                    return True
            print("\nFirmware requires a minimal version of ",
                  tos.min_version, ", the current OS has ",
                  os_info[tos.key], ".", sep="")

        return False

    def _extracted_file_path(self, name):
        """Return the path of an extracted flat archive member, or None."""
        if (not isinstance(name, str) or '\0' in name
                or name in ('', '.', '..')
                or name != os.path.basename(name)):
            return None
        path = self.get_file_path(name)
        if path not in self.extracted_files or not os.path.isfile(path):
            return None
        return path

    def _compatible_firmware_entries(self, firmware_type):
        """Return all manifest entries compatible with the current device."""
        candidates = []
        global_target_os = getattr(self._jsonobj, "target_os", [])
        for firmware in self._jsonobj.firmware:
            target_boards = getattr(firmware, "target_boards", [])
            if self._board_info.board_name not in target_boards:
                continue
            # Be forward compatible, the previous uboot firmware tarballs
            # do not have a type node.
            if not hasattr(firmware, "type"):
                firmware.type = self.FIRMWARE_TYPES[0]
            if firmware.type != firmware_type:
                continue
            # A firmware entry may override the package-wide OS constraint.
            target_os = getattr(firmware, "target_os", global_target_os)
            if not target_os or self.__check_os(
                    target_os, self._board_info.os_info):
                candidates.append(firmware)
        return candidates

    def _selected_firmware_entry(self):
        """Return the uniquely compatible primary firmware entry, or None."""
        candidates = self._compatible_firmware_entries(self.FIRMWARE_TYPES[0])
        if not candidates:
            return None
        if len(candidates) == 1:
            return candidates[0]
        names = [str(getattr(firmware, "name", "")) for firmware in candidates]
        raise UpgradeError(
            "Firmware package contains multiple compatible images for board "
            f"'{self._board_info.board_name}': {', '.join(names)}. "
            "Provide an unambiguous firmware package.",
            ErrorCode.INVALID_FIRMWARE.value,
        )

    def inspect(self):
        """Return compatible package images without touching the flash."""
        selected = self._selected_firmware_entry()
        firmware_name = getattr(selected, "name", None) if selected is not None else ""
        if not firmware_name:
            raise UpgradeError(
                self.compatibility_error(),
                ErrorCode.INVALID_FIRMWARE.value,
            )
        image_path = self._extracted_file_path(firmware_name)
        if image_path is None:
            raise UpgradeError(
                f"Firmware image '{firmware_name}' is missing from the package",
                ErrorCode.INVALID_FIRMWARE.value,
            )
        size = os.path.getsize(image_path)
        if size != BootloaderFirmware.IMAGE_SIZE:
            raise UpgradeError(
                f"Unexpected size for {firmware_name}: {size} bytes, "
                f"expected {BootloaderFirmware.IMAGE_SIZE}",
                ErrorCode.INVALID_FIRMWARE.value,
            )
        self.get_file_name('env')
        return {
            "firmware_name": firmware_name,
            "target_version": getattr(selected, "version", None),
            "description": getattr(selected, "description", None),
            "target_board": self._board_info.board_name,
        }

    def compatibility_error(self):
        """Explain why no firmware entry can be selected for this device."""
        firmware_entries = getattr(self._jsonobj, "firmware", [])
        board_matches = [
            firmware for firmware in firmware_entries
            if self._board_info.board_name in getattr(firmware, "target_boards", [])
        ]
        if not board_matches:
            supported = sorted({
                board
                for firmware in firmware_entries
                for board in getattr(firmware, "target_boards", [])
            })
            return (
                f"Firmware package does not target this board '{self._board_info.board_name}'. "
                f"Supported boards: {', '.join(supported) or 'none'}"
            )
        return (
            f"Firmware package contains no compatible image for board "
            f"'{self._board_info.board_name}' and OS version "
            f"'{self._board_info.os_info.get('VERSION_ID', 'unknown')}'"
        )

    def compatible_firmware_names(self, firmware_type):
        """Return all package images compatible with the current device."""
        if self.FIRMWARE_TYPES[1] == firmware_type:
            selected = self._selected_firmware_entry()
            if selected is None:
                raise UpgradeError(
                    self.compatibility_error(),
                    ErrorCode.INVALID_FIRMWARE.value,
                )
            image = getattr(selected, 'name', None)
            name = getattr(selected, 'environment', self.UBOOT_ENV_FILE)
            reserved = {'env_assemble_file', self.CONF_JSON}
            if isinstance(image, str):
                reserved.update((image, image + self.FIRMWARE_SIG_EXT))
            path = self._extracted_file_path(name)
            if (path is None
                    or name in reserved
                    or not self.MEMBER_NAME_RE.fullmatch(name)
                    or not os.path.getsize(path)):
                raise UpgradeError('Invalid or missing U-Boot environment',
                                   ErrorCode.INVALID_FIRMWARE.value)
            return [name]
        if self.FIRMWARE_TYPES[2] == firmware_type:
            return [self.CONF_JSON]
        return [
            firmware.name
            for firmware in self._compatible_firmware_entries(firmware_type)
        ]

    def get_file_name(self, firmware_type):
        """Return the uniquely compatible package image name."""
        if firmware_type != self.FIRMWARE_TYPES[0]:
            return self.compatible_firmware_names(firmware_type)[0]
        selected = self._selected_firmware_entry()
        return selected.name if selected is not None else ""

    def get_file(self, name):
        """Get the file object of specified name"""
        file = self._extracted_file_path(name)
        if file is None:
            raise UpgradeError(
                f"Firmware package file is unavailable: {name}",
                ErrorCode.INVALID_FIRMWARE.value,
            )
        try:
            return open(file, 'rb')
        except OSError as error:
            raise UpgradeError(
                f"Firmware package file is unavailable: {name}",
                ErrorCode.INVALID_FIRMWARE.value,
            ) from error

    def get_file_path(self, name):
        """Get the file object of specified name"""
        file = os.path.join(self.extract_path, name)

        return file

    def get_preserved_uboot_env_names(self) -> list[str]:
        """Return the U-Boot environment names selected for preservation."""
        names = self.env_list or self.__get_suggest_preserved_uboot_env()
        if isinstance(names, str):
            names = names.split(',')
        if not isinstance(names, (list, tuple)):
            raise UpgradeError(
                "Invalid preserved U-Boot environment list",
                ErrorCode.INVALID_FIRMWARE.value,
            )
        if any(not isinstance(name, str) or not name.strip()
               for name in names):
            raise UpgradeError(
                "Invalid preserved U-Boot environment name",
                ErrorCode.INVALID_FIRMWARE.value,
            )
        return [name.strip() for name in names]

    def __get_suggest_preserved_uboot_env(self):
        """Get the default uboot env list from tarball"""
        try:
            return self._jsonobj.suggest_preserved_uboot_env
        except Exception:
            raise UpgradeError("Get suggested preserved uboot env failed")

    def get_preserved_uboot_env(self):
        try:
            preserved_uboot_env_name = self.get_preserved_uboot_env_names()
            if not preserved_uboot_env_name:
                return []

            preserved_uboot_env_value = []
            for env_name in preserved_uboot_env_name:
                try:
                    env_value = subprocess.run(
                        ["fw_printenv", env_name],
                        stdout=subprocess.PIPE, text=True, check=True,
                        timeout=10).stdout.strip()
                except (OSError, subprocess.CalledProcessError,
                        subprocess.TimeoutExpired) as error:
                    raise UpgradeError(
                        "Failed to read preserved U-Boot environment",
                        ErrorCode.FAILED.value,
                    ) from error
                if not env_value:
                    raise UpgradeError(
                        "Failed to read preserved U-Boot environment",
                        ErrorCode.FAILED.value,
                    )
                preserved_uboot_env_value.append(env_value)

            return preserved_uboot_env_value
        except UpgradeError as e:
            raise UpgradeError(e.err, e.code) from e

    def __remove_line_by_index(self, file, index):
        with open(file, 'r+') as fp:
            lines = fp.readlines()
            fp.seek(0)
            fp.truncate()
            for number, line in enumerate(lines):
                if number != index:
                    fp.write(line)

    def __remove_duplicate_default_env(self, uboot_env_file, env_list):
        with open(uboot_env_file, 'r', encoding='utf-8') as f:
            default_env_list = [i.split('=')[0] for i in f.readlines()]
        for value in env_list:
            if value.split('=')[0] in default_env_list:
                value_index = default_env_list.index(value.split('=')[0])
                self.__remove_line_by_index(uboot_env_file, value_index)

    def generate_env_firmware(self, env_list):
        """Generate the update env file based on env_list"""
        uboot_default_env_file = self.get_file_path(self.get_file_name('env'))
        uboot_env_assemble_file = os.path.join(
            self.extract_path, "env_assemble_file")
        # assemble the env
        shutil.copy(uboot_default_env_file, uboot_env_assemble_file)
        self.__remove_duplicate_default_env(uboot_env_assemble_file, env_list)

        with open(uboot_env_assemble_file, encoding="utf-8", mode="a") as file:
            for value in env_list:
                file.write(value)
                file.write("\n")

        return uboot_env_assemble_file, open(uboot_env_assemble_file, 'rb')

    def verify_firmware_signature(self, firmware_name) -> bool:
        """
        Return True for a verified signature, False if verification was skipped.
        Raise UpgradeError for a missing required signature or a failed check.
        Expects a signature file with the same name as the firmware
        but with a .sig extension in the tarball.
        The public key is expected at PUBLIC_KEY_PATH.
        """
        firmware_path = self._extracted_file_path(firmware_name)
        if firmware_path is None:
            raise UpgradeError(f"Firmware file not found: {firmware_name}",
                               ErrorCode.INVALID_FIRMWARE.value)
        signature_path = firmware_path + self.FIRMWARE_SIG_EXT
        if not os.path.exists(signature_path):
            if self._board_info.board_name in self.UNSIGNED_ALLOWED_BOARDS:
                print(
                    f"Signature file not found for {firmware_name}; "
                    f"unsigned firmware is allowed on '{self._board_info.board_name}'."
                )
                return False
            # When verification is requested, the signature file is mandatory
            # on secure-boot-capable boards.
            if self.verify_package:
                raise UpgradeError(f"Signature file not found {signature_path}. Signature verification is enabled, but the .sig file is missing.",
                                   ErrorCode.MISSING_SIGNATURE.value)
            else:
                # This case should ideally not be reached if package verification
                # is disabled, as this method is only called when it is enabled.
                # However, as a safeguard:
                print(f"Warning: Signature file not found for {firmware_name}. Skipping signature verification.")
                return False

        if not os.path.exists(self.PUBLIC_KEY_PATH):
            raise UpgradeError(f"Public key not found at {self.PUBLIC_KEY_PATH}. Cannot verify signature.",
                               ErrorCode.MISSING_PUBLIC_KEY.value)

        try:
            with open(self.PUBLIC_KEY_PATH, "rb") as f:
                pubkey = serialization.load_pem_public_key(f.read())

            with open(firmware_path, "rb") as f:
                message = f.read()

            with open(signature_path, "rb") as f:
                sig = f.read()

            pubkey.verify(sig, message, padding.PKCS1v15(), hashes.SHA512())
            print(f"Signature for {firmware_name} is GOOD.")
            return True
        except InvalidSignature:
            raise UpgradeError(f"BAD SIGNATURE for {firmware_name}. Firmware is malicious or corrupted. Aborting update.",
                               ErrorCode.BAD_SIGNATURE.value)
        except Exception as e:
            raise UpgradeError(f"Error during signature verification for {firmware_name}: {e}",
                               ErrorCode.FAILED.value)

class BoardInfo(object):
    """The BoardInfo represents the updating IOT2050 board information"""
    def __init__(self):
        self.board_name = self._get_board_name()
        self.os_info = self._get_os_info()

    def _get_board_name(self) -> str:
        """
        Get the board name by checking the device tree node
        /proc/device-tree/model
        """
        with open('/proc/device-tree/model') as f_model:
            board_name = f_model.read().strip('\0')

        return board_name

    def _get_os_info(self) -> dict:
        '''
        Get the OS information by parsing the /etc/os-release

        Returned is a dict that converted from /etc/os-release, for example:
            NAME="debian"
            VERSION_ID="3.1.1"

        =>
            {
                "NAME": "debian"
                "VERSION_ID": "3.1.1"
            }
        '''
        with open('/etc/os-release') as f:
            return {
                l.split('=')[0]:
                l.strip().split('=')[-1].strip('"')
                for l in f.readlines()
            }

class NonInteractiveInterface(object):
    """Progress adapter for trusted callers such as the local manager."""

    def __init__(self, progress=None):
        self.progress = progress or (lambda phase, message=None: None)

    def report(self, stage, message=None):
        self.progress(stage, message)

    def progress_bar(self, info="", interval=0.2, start=True):
        if start and info:
            self.report(info.lower().replace(" ", "-"))


def inspect_firmware(firmware_path):
    """Validate a uniquely compatible package without accessing flash."""
    interactor = NonInteractiveInterface()
    with open(firmware_path, "rb") as archive:
        package = FirmwareTarball(archive, interactor, None, True)
        try:
            details = package.inspect()
            package.verify_firmware_signature(details["firmware_name"])
            return details
        finally:
            package.close()


def update_firmware(firmware_path, backup_dir=None,
                           preserve_list=None, reset=False, progress=None,
                           public_key_path=None, backup=True,
                           verify_package=True):
    """Perform a package update without prompts or reboot.

    The rollback backup is created once; only the flash step is retried on
    transient write failures. Verification, signature and compatibility
    failures are deterministic and are not retried.
    """
    interactor = NonInteractiveInterface(progress)
    with open(firmware_path, "rb") as archive:
        package = FirmwareTarball(
            archive, interactor, preserve_list,
            verify_package=verify_package,
        )
        updater = None
        try:
            if public_key_path is not None:
                package.PUBLIC_KEY_PATH = public_key_path
            details = package.inspect()
            selected_name = details["firmware_name"]
            # Verify before FirmwareUpdate gathers environment state or opens
            # flash devices. FirmwareUpdate verifies again immediately before
            # writing, using the same private extracted files.
            if verify_package:
                package.verify_firmware_signature(selected_name)
            if not reset:
                preserved_names = package.get_preserved_uboot_env_names()
                if preserved_names:
                    current_fw_version = None
                    try:
                        current_fw_version = subprocess.run(
                            ["fw_printenv", "-n", "fw_version"],
                            capture_output=True, text=True, check=True,
                            timeout=10,
                        ).stdout.strip()
                    except (OSError, subprocess.CalledProcessError,
                            subprocess.TimeoutExpired):
                        pass

                    target_fw_version = details.get("target_version")
                    security_versions = [
                        f"{label} ({fw_version})"
                        for label, fw_version in (
                            ("current firmware", current_fw_version),
                            ("target firmware", target_fw_version),
                        )
                        if firmware_version_at_least(
                            fw_version, FirmwareTarball.SECURITY_ENV_MIN_VERSION
                        )
                    ]

                    if security_versions:
                        verb = "have" if len(security_versions) > 1 else "has"
                        progress and progress(
                            "security-env-preserve-warning",
                            f"\033[1mWarning: The {' and '.join(security_versions)} "
                            f"likely {verb} security enabled. When security is "
                            "enabled, only U-Boot environment variables on the "
                            "firmware's security whitelist, such as boot_targets, "
                            "can be preserved. Preservation of variables outside "
                            "the whitelist may not take effect.\033[0m",
                        )
            updater = FirmwareUpdate(
                package, backup_dir, interactor,
                rollback=False, reset=reset,
                verify_package=verify_package,
            )
            if backup:
                progress and progress("preparing-backup")
                updater.backup()
                progress and progress("backup-ended")
            progress and progress("flashing-system")
            last_error = None
            for attempt in range(4):
                try:
                    updater.update()
                    last_error = None
                    break
                except UpgradeError as error:
                    last_error = error
                    # Deterministic failures: retrying the flash step cannot
                    # help, so surface them immediately.
                    if error.code in (
                            ErrorCode.INVALID_FIRMWARE.value,
                            ErrorCode.MISSING_SIGNATURE.value,
                            ErrorCode.MISSING_PUBLIC_KEY.value,
                            ErrorCode.BAD_SIGNATURE.value):
                        raise
                    if attempt < 3:
                        print(f"{error.err}, trying again!")
                        progress and progress("retrying-flash")
            if last_error is not None:
                raise last_error
            return {
                **details,
                "backup_path": updater.rollback_fw_tar if backup else None,
                "reboot_required": True,
            }
        finally:
            if updater is not None:
                updater.close()
            package.close()


def force_update_firmware(firmware_path, progress=None):
    """Perform a raw U-Boot update without a package backup."""
    interactor = NonInteractiveInterface(progress)
    with open(firmware_path, "rb") as firmware:
        updater = ForceUpdate(interactor, firmware)
        progress and progress("flashing-system")
        updater.update()
    return {
        "mode": "force",
        "reboot_required": True,
    }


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


def inspect_system_rollback(backup_dir=None):
    """Inspect the shared local rollback artifact without touching flash."""
    rollback_path = resolve_rollback_path(backup_dir)
    if not os.path.isfile(rollback_path) or not tarfile.is_tarfile(rollback_path):
        raise UpgradeError(
            "No rollback firmware exists", ErrorCode.ROLLBACK_FAILED.value)
    metadata_path = rollback_path + ".json"
    try:
        with open(metadata_path, encoding="utf-8") as metadata_file:
            metadata = json.load(metadata_file)
        digest = hashlib.sha256()
        with open(rollback_path, "rb") as backup_file:
            for chunk in iter(lambda: backup_file.read(1024 * 1024), b""):
                digest.update(chunk)
        if metadata.get("size") != os.path.getsize(rollback_path) or \
           metadata.get("sha256") != digest.hexdigest():
            raise UpgradeError(
                "Rollback backup integrity check failed",
                ErrorCode.ROLLBACK_FAILED.value,
            )
    except (OSError, ValueError, KeyError) as error:
        raise UpgradeError(
            "Rollback backup metadata is unavailable",
            ErrorCode.ROLLBACK_FAILED.value,
        ) from error
    return {
        "available": True,
        "size": metadata["size"],
        "sha256": metadata["sha256"],
        "created_at": metadata.get("created_at"),
        "updater_version": metadata.get("updater_version"),
        "source": "shared-local-backup",
    }


def rollback_firmware(backup_dir=None, progress=None):
    """Perform one non-interactive rollback using the shared local backup."""
    progress and progress("preparing-rollback")
    details = inspect_system_rollback(backup_dir)
    interactor = NonInteractiveInterface(progress)
    rollback_root = backup_dir
    updater = None
    try:
        updater = FirmwareUpdate(
            None, rollback_root, interactor, rollback=True,
            verify_package=False,
        )
        progress and progress("flashing-system")
        updater.update()
        return {
            **details,
            "mode": "rollback",
            "reboot_required": True,
        }
    except UpgradeError as error:
        if error.code == ErrorCode.ROLLBACK_FAILED.value:
            raise
        raise UpgradeError(error.err, ErrorCode.ROLLBACK_FAILED.value) \
            from error
    except Exception as error:
        raise UpgradeError(str(error), ErrorCode.ROLLBACK_FAILED.value) \
            from error
    finally:
        if updater is not None:
            updater.close()


if __name__ == '__main__':
    serve()
