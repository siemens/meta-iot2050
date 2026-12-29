#
# Copyright (c) Siemens AG, 2020-2025
#
# Authors:
#  Chao Zeng <chao.zeng@siemens.com>
#  Li Hua Qian <huaqian.li@siemens.com>
#
# This file is subject to the terms and conditions of the MIT License.  See
# COPYING.MIT file in the top-level directory.
#

PR = "6"
CHANGELOG_V = "${PV}-${PR}"

DESCRIPTION = "OSPI Firmware Update Scripts"
MAINTAINER = "chao.zeng@siemens.com"

SRC_URI = " \
    file://update.conf.json.tmpl \
    file://iot2050-fwu-service.py \
    file://fwu_system.py \
    file://fwu_package.py \
    file://iot2050-firmware-update.tmpl \
    file://iot2050-fwu.service \
    file://gRPC/iot2050-firmware.proto \
    file://gRPC/iot2050_firmware_pb2.py \
    file://gRPC/iot2050_firmware_pb2_grpc.py \
    file://gRPC/iot2050_firmware_pb2.pyi \
    file://custMpk.crt"
SRC_URI:append:trust-center = " file://tc-pub.pem"
SRC_URI:remove:trust-center = " file://custMpk.crt"

OS_VERSION_KEY ?= "BUILD_ID"
MIN_OS_VERSION ?= "V01.01.01"

TEMPLATE_FILES = "update.conf.json.tmpl iot2050-firmware-update.tmpl"
TEMPLATE_VARS += "OS_VERSION_KEY MIN_OS_VERSION IMAGE_FULLNAME"

DPKG_ARCH = "any"

inherit dpkg-raw iot2050-demo-signing-warning

IOT2050_WARN_DEMO_SIGNING_KEYS = "1"
IOT2050_WARN_DEMO_SIGNING_KEYS:trust-center = "0"

DEBIAN_DEPENDS = "python3-cryptography, python3-grpcio, python3-packaging, u-boot-tools, iot2050-firmware-common"
DEBIAN_BUILD_DEPENDS = "openssl"
DEPENDS = "iot2050-firmware-common"

do_install[prefuncs] += "iot2050_warn_demo_signing_keys"

do_install() {
    install -v -d ${D}/usr/share/iot2050/fwu
    install -m 644 ${WORKDIR}/fwu_system.py ${WORKDIR}/fwu_package.py ${D}/usr/share/iot2050/fwu/
    install -v -m 755 ${WORKDIR}/iot2050-firmware-update \
        ${D}/usr/share/iot2050/fwu/
    install -v -m 755 ${WORKDIR}/iot2050-fwu-service.py \
        ${D}/usr/share/iot2050/fwu/

    install -v -d ${D}/usr/sbin/
    ln -sf ../share/iot2050/fwu/iot2050-firmware-update \
        ${D}/usr/sbin/iot2050-firmware-update
    install -v -d ${D}/usr/bin/
    ln -sf ../share/iot2050/fwu/iot2050-fwu-service.py \
        ${D}/usr/bin/iot2050-fwu-service

    install -v -d ${D}/usr/share/iot2050/fwu/gRPC/
    install -v -m 755 ${WORKDIR}/gRPC/iot2050_firmware_pb2.py \
        ${D}/usr/share/iot2050/fwu/gRPC/
    install -v -m 755 ${WORKDIR}/gRPC/iot2050_firmware_pb2_grpc.py \
        ${D}/usr/share/iot2050/fwu/gRPC/
    install -v -m 644 ${WORKDIR}/gRPC/iot2050_firmware_pb2.pyi \
        ${D}/usr/share/iot2050/fwu/gRPC/
    install -v -m 755 ${WORKDIR}/gRPC/iot2050-firmware.proto \
        ${D}/usr/share/iot2050/fwu/gRPC/

    install -v -d ${D}/usr/lib/systemd/system
    install -v -m 644 ${WORKDIR}/iot2050-fwu.service \
        ${D}/usr/lib/systemd/system/

    install -v -m 644 ${WORKDIR}/update.conf.json ${D}/usr/share/iot2050/fwu/

    if [ -f ${WORKDIR}/tc-pub.pem ]; then
        cp ${WORKDIR}/tc-pub.pem ${WORKDIR}/public.key
    else
        openssl x509 -in ${WORKDIR}/custMpk.crt -pubkey -noout > ${WORKDIR}/public.key
    fi

    install -v -m 644 ${WORKDIR}/public.key ${D}/usr/share/iot2050/fwu/
}

do_deploy_deb:append() {
    cp -f "${WORKDIR}/${PN}_${CHANGELOG_V}_arm64.deb" "${DEPLOY_DIR_IMAGE}/"
}

do_deploy_deb[dirs] = "${DEPLOY_DIR_IMAGE}"
