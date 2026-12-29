# Copyright (c) Siemens AG, 2026
# SPDX-License-Identifier: MIT

PR = "1"
CHANGELOG_V = "${PV}-${PR}"

DESCRIPTION = "IOT2050 Firmware Center Cockpit plugin"
MAINTAINER = "Siemens AG"

inherit dpkg-raw

DEPENDS = "iot2050-firmware-update"

SRC_URI = " \
    file://manifest.json \
    file://index.html \
    file://firmware.css \
    file://firmware.js \
    file://firmware-center.py \
    file://device_info.py \
    file://staging.py \
    file://iot2050-firmware-staging-gc.service \
    file://iot2050-firmware-staging-gc.timer \
    "

DEBIAN_DEPENDS = "cockpit, iot2050-firmware-update (>= 2.0.0-3)"
DEBIAN_CONFLICTS = "iot2050-fwmgr, iot2050-firmware-backend-sm"
DEBIAN_REPLACES = "iot2050-fwmgr"

do_install() {
    install -d ${D}/usr/lib/iot2050/cockpit-firmware ${D}/usr/lib/systemd/system
    install -m 755 ${WORKDIR}/firmware-center.py ${D}/usr/lib/iot2050/cockpit-firmware/
    install -m 644 ${WORKDIR}/device_info.py ${WORKDIR}/staging.py ${D}/usr/lib/iot2050/cockpit-firmware/
    install -m 644 ${WORKDIR}/iot2050-firmware-staging-gc.* ${D}/usr/lib/systemd/system/
    install -v -d ${D}/usr/share/cockpit/iot2050-firmware/
    install -v -m 644 ${WORKDIR}/manifest.json \
        ${D}/usr/share/cockpit/iot2050-firmware/
    install -v -m 644 ${WORKDIR}/index.html \
        ${D}/usr/share/cockpit/iot2050-firmware/
    install -v -m 644 ${WORKDIR}/firmware.css \
        ${D}/usr/share/cockpit/iot2050-firmware/
    install -v -m 644 ${WORKDIR}/firmware.js \
        ${D}/usr/share/cockpit/iot2050-firmware/
}

do_prepare_build:append() {
    cat <<EOF >> ${S}/debian/rules

override_dh_installsystemd:
	dh_installsystemd iot2050-firmware-staging-gc.timer
EOF
}
