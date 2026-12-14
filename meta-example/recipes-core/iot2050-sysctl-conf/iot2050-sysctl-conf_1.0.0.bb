#
# Copyright (c) Siemens AG, 2026
#
# Authors:
#  Baocheng Su <baocheng.su@siemens.com>
#
# SPDX-License-Identifier: MIT
#

PR = "1"
CHANGELOG_V = "${PV}-${PR}"

inherit dpkg-raw

DESCRIPTION = "IOT2050 sysctl network hardening configuration"

DEBIAN_DEPENDS = "systemd"

SRC_URI = " \
    file://99-iot2050-network-hardening.conf \
    file://postinst \
    "

do_install() {
    install -d -m 755 ${D}/etc/sysctl.d
    install -m 644 ${WORKDIR}/99-iot2050-network-hardening.conf ${D}/etc/sysctl.d/
}
