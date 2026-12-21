#
# Copyright (c) Siemens AG, 2022-2026
#
# Authors:
#  Su Baocheng <baocheng.su@siemens.com>
#  Li Hua Qian <huaqian.li@siemens.com>
#
# This file is subject to the terms and conditions of the MIT License.  See
# COPYING.MIT file in the top-level directory.
#

require u-boot-iot2050.inc

PR = "2"
CHANGELOG_V = "${PV}-${PR}"

SRC_URI += " \
    https://git.u-boot-project.org/u-boot/u-boot/-/archive/v${PV}/u-boot-v${PV}.tar.bz2 \
    file://0001-arm-dts-iot2050-Add-overlay-for-DMA-isolation-for-de.patch \
    file://0002-board-siemens-iot2050-Generalize-overlay_prepare.patch \
    file://0003-board-siemens-iot2050-Allow-to-enable-and-adjust-res.patch \
    file://0004-arm-dts-iot2050-Enforce-DMA-isolation-for-devices-be.patch \
    file://0005-remoteproc-k3-add-config-to-gate-R5F-firmware-authen.patch \
    file://0006-u-boot-iot2050-Add-openssl-provider-support.patch \
    file://0007-dts-k3-am65-iot2050-Switch-to-SHA512-for-FIT-image-p.patch \
    file://0008-tools-iot2050-Switch-to-SHA512-for-signing.patch \
    file://0009-lib-efi_loader-Silence-missing-EFI-var-file-on-first.patch \
    file://0010-tools-fdtgrep-Preserve-SPL-DTB-padding.patch \
    file://0011-configs-iot2050-Add-SPL-FDT-padding.patch \
    file://0012-arm64-dts-ti-iot2050-Keep-SPI-NOR-in-SPL.patch \
    file://0013-arm-k3-Fix-SPL-reserved-memory-fixup-order.patch \
    file://0014-arm-armv8-mmu-Match-reserved-memory-basenames.patch \
    file://0015-board-siemens-iot2050-Add-Arduino-rev-support.patch \
    file://0016-spi-cadence-qspi-Avoid-DMA-for-non-DMA-controllers.patch \
    file://0017-board-siemens-iot2050-Switch-to-standard-EFI-boot.patch \
    file://0018-configs-iot2050-Disable-SPI_FLASH_UNLOCK_ALL.patch \
    file://0019-u-boot-iot2050-Add-manual-boot-commands-for-MMC-and-.patch \
    "

SRC_URI[sha256sum] = "5be3cddfd5e6ac023dbdc62b2a117231de2c180dcc598f3788e5b482c21fa28c"

S = "${WORKDIR}/u-boot-v${PV}"
