#
# Copyright (c) Siemens AG, 2026
#
# SPDX-License-Identifier: MIT
#
# Why build python3-snap7 from source instead of using Debian testing (forky):
# - Debian 13 (trixie) does not ship python3-snap7; it is only available in
#   testing (forky) / unstable (sid).
# - Mixing Debian testing APT sources with trixie (FrankenDebian) risks
#   dependency drift and breaks reproducible builds, as testing packages can
#   change or be removed at any time (e.g. autoremoval due to RC bugs).
# - Upstream Debian packaging in testing/sid targets debhelper-compat (= 14),
#   which is not supported in trixie (max compat 13).
# - Building from a pinned upstream commit keeps the image self-contained,
#   reproducible, and compliant with source archival / clearing requirements.
#

inherit dpkg

DESCRIPTION = "Pure Python S7 communication library for Siemens PLCs"

SRC_URI = "git://github.com/gijzelaerr/python-snap7.git;protocol=https;nobranch=1"
SRCREV = "28bb2c89bde92795af76e61ecc201cf61c0f42b1"

SRC_URI += " \
    file://debian/control \
    file://debian/rules \
    "

S = "${WORKDIR}/git"

DPKG_ARCH = "all"
PROVIDES += "python3-snap7"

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
