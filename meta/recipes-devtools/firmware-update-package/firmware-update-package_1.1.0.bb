#
# Copyright (c) Siemens AG, 2023-2026
#
# Authors:
#  Li Hua Qian <huaqian.li@siemens.com>
#
# This file is subject to the terms and conditions of the MIT License.  See
# COPYING.MIT file in the top-level directory.
#
DESCRIPTION = "Generate The Firmware Update Package"
MAINTAINER = "Li Hua Qian <huaqian.li@siemens.com>"
PR = "3"
CHANGELOG_V = "${PV}-${PR}"

inherit dpkg iot2050-demo-signing-warning

LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

DEBIAN_BUILD_DEPENDS = "python3:native, python3-cryptography:native"
DEPENDS:append:trust-center = " trust-center-credential trust-center-remote-signer"
DEBIAN_BUILD_DEPENDS:append:trust-center = ", trust-center-credential, trust-center-remote-signer"
SIGNING_METHOD:trust-center ?= "production"
IOT2050_WARN_DEMO_SIGNING_KEYS = "${@ '1' if (d.getVar('SIGNING_METHOD') or '') != 'production' else '0'}"

SRC_URI = " \
    file://fwu_package.py \
    file://iot2050-generate-fwu-tarball.py \
    file://update.conf.json.tmpl \
    file://custMpk.pem \
    file://debian"
SRC_URI:remove:trust-center = " file://custMpk.pem"

S = "${WORKDIR}/${P}"

# Downstream layers can replace this task and its dependencies together.
# Stage only the files referenced by the firmware manifest in the source tree.
do_prepare_firmware[depends] = "u-boot-iot2050:do_deploy"
do_prepare_firmware[cleandirs] = "${S}/firmware"
do_prepare_firmware() {
    for file in iot2050-pg1-image-boot.bin iot2050-pg2-image-boot.bin u-boot-initial-env; do
        install -m 0644 "${DEPLOY_DIR_IMAGE}/$file" "${S}/firmware/"
    done
}
addtask prepare_firmware after do_patch before do_prepare_build

do_prepare_build[cleandirs] += "${S}/debian"
do_prepare_build[prefuncs] += "iot2050_warn_demo_signing_keys"
do_prepare_build() {
    deb_debianize
    rm -f ${S}/debian/compat

    install -m 0644 ${WORKDIR}/debian/${PN}.install ${S}/debian/${PN}.install
    install -m 0755 ${WORKDIR}/debian/rules ${S}/debian/rules
    cp ${WORKDIR}/iot2050-generate-fwu-tarball.py ${S}/
    cp ${WORKDIR}/fwu_package.py ${S}/
    cp ${WORKDIR}/update.conf.json.tmpl ${S}/

    if [ "${SIGNING_METHOD}" != "production" ]; then
        cp ${WORKDIR}/custMpk.pem ${S}/
    fi

    cat <<EOF > ${S}/vars.mk
ISAR_RELEASE_VERSION := $(${ISAR_RELEASE_CMD})
SIGNING_METHOD := ${SIGNING_METHOD}
EOF
}

do_deploy() {
    dpkg --fsys-tarfile ${WORKDIR}/${PN}_${PV}*.deb | \
        tar xOf - "./usr/share/iot2050/fwu/IOT2050-FW-Update-PKG-$(${ISAR_RELEASE_CMD}).tar.xz" \
        > "${DEPLOY_DIR_IMAGE}/IOT2050-FW-Update-PKG-$(${ISAR_RELEASE_CMD}).tar.xz"
}

addtask deploy after do_dpkg_build before do_build
do_deploy[dirs] = "${DEPLOY_DIR_IMAGE}"
