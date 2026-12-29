#!/usr/bin/env python3
#
# Copyright (c) Siemens AG, 2023
#
# Authors:
#  Li Hua Qian <huqqian.li@siemens.com>
#
# SPDX-License-Identifier: MIT
#
import hashlib
import json
import ctypes
from types import SimpleNamespace as Namespace
import os
from pathlib import Path

EIO_FS_FW_VER = '/eiofs/proc/version'
EIO_FWU_META = '/usr/lib/iot2050/eio/firmware-version'
EIO_FWU_MAP3_FW_BIN = '/usr/lib/iot2050/eio/map3-fw.bin'


class UpgradeError(Exception):
    def __init__(self, ErrorInfo):
        super().__init__(self)
        self.err = ErrorInfo

    def __str__(self):
        return self.err


class FlashRomProgrammer():
    def __init__(self, prog_name, prog_param, chip_names):
        self.c_lib = ctypes.CDLL("libflashrom.so.1")
        self.flashprog = ctypes.c_void_p()
        self.flashctx = ctypes.c_void_p()
        self.programmer_started = False
        self.prog_name = ctypes.create_string_buffer(prog_name)
        self.prog_param = ctypes.create_string_buffer(prog_param)
        self.chip_names = ctypes.create_string_buffer(chip_names) if chip_names else None

        if self.c_lib.flashrom_init(1):
            raise UpgradeError('Failed to initialize libflashrom')
        try:
            if self.c_lib.flashrom_programmer_init(ctypes.byref(self.flashprog),
                                                   self.prog_name, self.prog_param):
                raise UpgradeError('Failed to init flashrom programmer!')
            # libflashrom 1.4 can return success with a NULL programmer handle.
            # The global programmer still needs shutdown before the next update.
            self.programmer_started = True
            if self.c_lib.flashrom_flash_probe(ctypes.byref(self.flashctx),
                                              self.flashprog, self.chip_names):
                raise UpgradeError('Failed to probe flashrom programmer!')
        except Exception:
            self.release()
            raise

    def write(self, buffer, size):
        if self.c_lib.flashrom_image_write(self.flashctx,
                                              buffer,
                                              size,
                                              None):
            raise UpgradeError("Failed to write from flash!")

    def read(self, firmware, size):
        if self.c_lib.flashrom_image_read(self.flashctx,
                                             firmware,
                                             size):
            raise UpgradeError("Failed to read from flash!")

    def release(self):
        if self.flashctx:
            self.c_lib.flashrom_flash_release(self.flashctx)
        if self.programmer_started:
            self.c_lib.flashrom_programmer_shutdown(self.flashprog)
        self.c_lib.flashrom_shutdown()


class EIOFirmware():
    """The EIOFirmware class represents map3 flash operations"""
    # 1 MB in total
    MAP3_FLASH_SIZE_1_MB = 1024 * 1024
    # The first 784 KB
    MAP3_FIRMWARE_SIZE = 784 * 1024
    # The last 32 KB
    MAP3_CERTIFICATE_OFFSET = MAP3_FLASH_SIZE_1_MB - 32 * 1024

    def __init__(self, firmware):
        import gpiod
        from gpiod.line import Direction, Value

        if len(firmware) != self.MAP3_FLASH_SIZE_1_MB:
            raise UpgradeError('Expected a 1 MiB MAP3 image')
        self.firmware = firmware
        self.flash_prog = None
        try:
            chip, self.spi_mux_pin_offset = self.find_line_by_name('ASIC-spi-mux-ctrl')
            self.spi_mux_pin_request = gpiod.request_lines(
                chip,
                consumer="map3",
                config={self.spi_mux_pin_offset: gpiod.LineSettings(
                    direction=Direction.OUTPUT, output_value=Value.ACTIVE)},
            )
        except (OSError, RuntimeError, ValueError) as error:
            raise UpgradeError('Could not select the MAP3 SPI flash') from error

        try:
            self.flash_prog = \
                FlashRomProgrammer(b"linux_spi", b"dev=/dev/spidev1.0",
                                   None)
            self.write_firmware = self.__get_write_firmware()
        except Exception:
            self.close()
            raise

    def find_gpio_chips(self):
        import gpiod
        for entry in os.scandir("/dev/"):
            if gpiod.is_gpiochip_device(entry.path):
                yield entry.path

    def find_line_by_name(self, line_name):
        import gpiod
        for path in self.find_gpio_chips():
            with gpiod.Chip(path) as chip:
                try:
                    offset = chip.line_offset_from_id(line_name)
                    return path, offset
                except OSError:
                    # An OSError is raised if the name is not found.
                    continue

        raise RuntimeError(f"Line named '{line_name}' not found")

    def __get_write_firmware(self):
        read_buffer = ctypes.create_string_buffer(self.MAP3_FLASH_SIZE_1_MB)
        self.flash_prog.read(read_buffer, self.MAP3_FLASH_SIZE_1_MB)

        write_firmware = self.firmware
        # Firmware and certificate partitions are required, other
        # partitions are reserved.
        write_firmware = write_firmware[:self.MAP3_FIRMWARE_SIZE] \
            + read_buffer[self.MAP3_FIRMWARE_SIZE:self.MAP3_CERTIFICATE_OFFSET] \
            + write_firmware[self.MAP3_CERTIFICATE_OFFSET:]

        return write_firmware

    def write(self):
        """The EIOFirmware can write contents to map3 flash"""
        # Need to readback and save the reserved partions
        try:
            self.flash_prog.write(self.write_firmware,
                                  self.MAP3_FLASH_SIZE_1_MB)
        except UpgradeError as e:
            raise UpgradeError("EIOFirmware: {}".format(e.err))

    def read(self):
        """The EIOFirmware can read contents from map3 flash"""
        read_buffer = ctypes.create_string_buffer(self.MAP3_FLASH_SIZE_1_MB)
        try:
            self.flash_prog.read(read_buffer, self.MAP3_FLASH_SIZE_1_MB)
        except UpgradeError as e:
            raise UpgradeError("EIOFirmware: {}".format(e.err))

        return read_buffer

    def close(self):
        from gpiod.line import Value
        try:
            if self.flash_prog:
                self.flash_prog.release()
        finally:
            try:
                self.spi_mux_pin_request.set_value(self.spi_mux_pin_offset, Value.INACTIVE)
            finally:
                self.spi_mux_pin_request.release()


def update(path, bundled, progress):
    if bundled:
        info = FirmwareUpdateChecker(map3_fw_bin_path=path, strict=False).inspect()
        if not info['integrity']:
            raise UpgradeError('Bundled controller firmware failed integrity check')
        if info['status'] == 'up-to-date':
            return {'message': info['message']}
    progress('flashing-controller', 'Updating EIO controller...')
    controller = EIOFirmware(Path(path).read_bytes())
    try:
        controller.write()
        progress('verifying-controller', 'Verifying controller readback...')
        if controller.read().raw != controller.write_firmware:
            raise UpgradeError('Controller firmware readback failed')
    finally:
        controller.close()
    return {'reboot_required': True}


class FirmwareUpdateChecker():
    def __init__(self, fs_fw_ver_path=None,
                 fwu_meta_path=None,
                 map3_fw_bin_path=None,
                 strict=True):
        self.fs_fw_ver_path = fs_fw_ver_path or EIO_FS_FW_VER
        self.fwu_meta_path = fwu_meta_path or EIO_FWU_META
        self.map3_fw_bin_path = map3_fw_bin_path or EIO_FWU_MAP3_FW_BIN
        self.strict = strict
        self.fwu_meta = None
        self.metadata_error = None

        try:
            with open(self.fwu_meta_path, "r", encoding='ascii') as f:
                self.fwu_meta = json.load(
                    f, object_hook=lambda d: Namespace(**d))
        except (OSError, ValueError, AttributeError) as e:
            if self.strict:
                raise
            self.metadata_error = e

        try:
            with open(self.fs_fw_ver_path, "r", encoding='ascii') as f:
                self.eio_controller_current_fw_ver = f.readline().split(' ')[0]
        except OSError:
            self.eio_controller_current_fw_ver = None

    def inspect(self):
        """Return structured information about the bundled EIO firmware."""
        current_version = self.eio_controller_current_fw_ver
        if current_version is not None:
            current_version = current_version.strip()
        result = {
            'supported': self.eio_controller_current_fw_ver is not None,
            'current_version': current_version,
            'bundled_version': None,
            'metadata_sha1': None,
            'actual_sha256': None,
            'integrity': None,
            'update_needed': False,
            'status': 'unavailable',
            'status_code': 2,
            'message': '',
        }

        if self.metadata_error is not None or self.fwu_meta is None:
            result['message'] = 'EIO firmware metadata is missing or invalid!'
            return result

        try:
            result['bundled_version'] = self.fwu_meta.version
            result['metadata_sha1'] = self.fwu_meta.sha1sum
        except AttributeError:
            result['message'] = 'EIO firmware metadata is incomplete!'
            return result

        try:
            with open(self.map3_fw_bin_path, "rb") as f:
                firmware = f.read()
        except OSError:
            result['message'] = 'EIO firmware binary is missing!'
            return result

        actual_sha1 = hashlib.sha1(firmware).hexdigest()
        result['actual_sha256'] = hashlib.sha256(firmware).hexdigest()
        result['integrity'] = (
            result['metadata_sha1'].lower() == actual_sha1.lower())
        result['update_needed'] = (
            current_version is None or
            result['bundled_version'] != current_version)

        if not result['integrity']:
            result['status'] = 'corrupt'
            result['message'] = 'EIO firmware need update, however, the firmware checksum does not match, Binary may be corrupted!'
            return result

        if self.eio_controller_current_fw_ver is None:
            result['status'] = 'runtime-unavailable'
            result['status_code'] = 1
            result['message'] = 'Cannot read the current version. Check iot2050-eiofsd.service.'
        elif result['update_needed']:
            result['status'] = 'update-available'
            result['status_code'] = 1
            result['message'] = 'EIO controller update available. Run iot2050-fwu controller update.'
        else:
            result['status'] = 'up-to-date'
            result['status_code'] = 0
            result['message'] = 'EIO firmware is up-to-date, no need to update!'

        return result
