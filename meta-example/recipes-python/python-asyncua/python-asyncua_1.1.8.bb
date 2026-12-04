#
# Copyright (c) Siemens AG, 2026
#
# SPDX-License-Identifier: MIT
#
# Why build python3-asyncua 1.1.8 from source:
# - Debian 13 (trixie) does not ship python3-asyncua (the legacy python3-opcua
#   package was removed from Debian in 2022 and upstream recommends asyncua).
# - Pinning to v1.1.8 ensures compatibility with Debian trixie's
#   python3-cryptography (43.0.0), whereas asyncua 2.x requires
#   cryptography >= 45.0.0.
#

inherit dpkg

DESCRIPTION = "Pure Python OPC-UA client and server library (asyncio)"

SRC_URI = "git://github.com/FreeOpcUa/opcua-asyncio.git;protocol=https;nobranch=1"
SRCREV = "d8a5de3fe4050f82f39690bb43157a4b8e20c545"

SRC_URI += " \
    file://debian/control \
    file://debian/rules \
    "

S = "${WORKDIR}/git"

DPKG_ARCH = "all"
PROVIDES += "python3-asyncua"

DEB_BUILD_PROFILES = "nocheck"
DEB_BUILD_OPTIONS = "nocheck"

do_prepare_build[cleandirs] += "${S}/debian"
do_prepare_build() {
    deb_debianize
    rm -f ${S}/debian/compat
    cp ${WORKDIR}/debian/control \
       ${WORKDIR}/debian/rules \
       ${S}/debian/
    chmod +x ${S}/debian/rules
}
