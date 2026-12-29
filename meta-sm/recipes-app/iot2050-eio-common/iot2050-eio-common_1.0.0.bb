# Copyright (c) Siemens AG, 2026
# SPDX-License-Identifier: MIT

PR = "2"
CHANGELOG_V = "${PV}-${PR}"

DESCRIPTION = "Shared IPC helpers for IOT2050 EIO and event services"
MAINTAINER = "Siemens AG"

inherit dpkg-raw

SRC_URI = " \
    file://iot2050_eio_common.py \
    "

DEBIAN_DEPENDS = "python3"

do_install() {
    install -v -d ${D}/usr/lib/python3/dist-packages/
    install -v -m 644 ${WORKDIR}/iot2050_eio_common.py \
        ${D}/usr/lib/python3/dist-packages/
}
