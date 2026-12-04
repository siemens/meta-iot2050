#
# Copyright (c) Siemens AG, 2026
#
# SPDX-License-Identifier: MIT
#

inherit linux-module

DESCRIPTION = "IOT2050 SPI-NOR flash WPS write-protection control kernel module"

LICENSE = "gpl-2.0"
LIC_FILES_CHKSUM = "file://${LAYERDIR_core}/licenses/COPYING.GPLv2;md5=751419260aa954499f7abaabaa882bbe"

SRC_URI += "file://src"

S = "${WORKDIR}/src"
