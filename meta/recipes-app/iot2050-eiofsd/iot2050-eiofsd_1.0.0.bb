# Copyright (c) Siemens AG, 2023-2026
# SPDX-License-Identifier: MIT

PR = "3"
CHANGELOG_V = "${PV}-${PR}"

inherit dpkg-raw

DESCRIPTION = "IOT2050 host Extended IO FUSE daemon"
MAINTAINER = "baocheng.su@siemens.com"
SRC_URI = "file://iot2050-eiofsd.service"
DEBIAN_DEPENDS = "libfuse2, libgpiod3"

# SM or product layers supply the optional binaries under bin/ via SRC_URI.
do_prepare_build:append() {
    cat <<EOF >> ${S}/debian/rules

override_dh_installsystemd:
	dh_installsystemd --no-enable --no-start
EOF
}

do_install() {
    install -d ${D}/eiofs ${D}/usr/lib/systemd/system
    install -m 644 ${WORKDIR}/iot2050-eiofsd.service ${D}/usr/lib/systemd/system/
    if [ -s "${WORKDIR}/bin/iot2050-eiofsd" ]; then
        install -D -m 755 ${WORKDIR}/bin/iot2050-eiofsd ${D}/usr/bin/iot2050-eiofsd
    else
        bbwarn "EIOFS daemon missing; module firmware updates will be unavailable"
    fi
    if [ -s "${WORKDIR}/bin/map3-fw.bin" ] && [ -s "${WORKDIR}/bin/firmware-version" ]; then
        install -d ${D}/usr/lib/iot2050/eio
        install -m 644 ${WORKDIR}/bin/map3-fw.bin ${WORKDIR}/bin/firmware-version ${D}/usr/lib/iot2050/eio/
    else
        bbwarn "EIO controller firmware or metadata missing; no bundled image available"
    fi
}
