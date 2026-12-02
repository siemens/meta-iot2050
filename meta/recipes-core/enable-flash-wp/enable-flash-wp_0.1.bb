#
# Copyright (c) Siemens AG, 2026
#
# SPDX-License-Identifier: MIT
#

inherit dpkg-raw

DESCRIPTION = "Enable SPI-NOR flash write protection on first boot if unconfigured"

DEBIAN_DEPENDS = "systemd, kmod, iot2050-flash-wp-${KERNEL_NAME}"
RDEPENDS = "iot2050-flash-wp-${KERNEL_NAME}"

SRC_URI = " \
    file://enable-flash-wp-on-first-boot.service \
    file://enable-flash-wp.sh \
    file://postinst"

do_install() {
    install -d -m 755 ${D}/usr/lib/systemd/system
    install -m 644 ${WORKDIR}/enable-flash-wp-on-first-boot.service ${D}/usr/lib/systemd/system/

    install -d -m 755 ${D}/usr/share/enable-flash-wp
    install -m 755 ${WORKDIR}/enable-flash-wp.sh ${D}/usr/share/enable-flash-wp/
}
