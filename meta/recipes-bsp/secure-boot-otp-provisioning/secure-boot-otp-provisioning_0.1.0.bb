# Copyright (c) Siemens AG, 2022-2026
#
# Authors:
#  Su Bao Cheng <baocheng.su@siemens.com>
#
# SPDX-License-Identifier: MIT
#

inherit dpkg

DESCRIPTION = "Secure Boot OTP key provisioning tool"

PR = "1"
CHANGELOG_V = "${PV}-${PR}"

DEBIAN_BUILD_DEPENDS = "openssl, u-boot-tools, device-tree-compiler"

SRC_URI = " \
    file://its \
    file://keys/custMpk.crt \
    file://keys/custMpk.pem \
    file://keys/custSmpk.crt \
    file://keys/custSmpk.pem \
    file://keys/custBmpk.crt \
    file://keys/custBmpk.pem \
    file://make-otpcmd.sh \
    file://rules.tmpl"


DEPENDS:append:trust-center = " trust-center-remote-signer"
DEBIAN_BUILD_DEPENDS:append:trust-center = ", trust-center-remote-signer"

OTPCMD_MODE ?= "provision"
OTPCMD_ITS ?= "its/key-${OTPCMD_MODE}.its"
OTP_MPK ?= "./keys/custMpk.pem"
OTP_SMPK ?= "./keys/custSmpk.pem"
OTP_BMPK ?= ""

OTP_MPK:trust-center ?= "/usr/share/trust-center-credential/trust-center-mpk.crt"
OTP_SMPK:trust-center ?= "/usr/share/trust-center-credential/trust-center-smpk.crt"

SB_SIGN_KEY:trust-center = "extsign:dummy"
SB_SIGN_OPT:trust-center = "-provider extsign_provider"
OPENSSL_ENVS:trust-center = "OPENSSL_CONF=/usr/share/trust-center-remote-signer/openssl.conf \
    OPENSSL_MODULES=/usr/lib/extsign-provider"

OTPCMD_KEYS ?= "${OTP_MPK} ${OTP_SMPK} ${OTP_BMPK}"

TEMPLATE_FILES = "rules.tmpl"
TEMPLATE_VARS += "OTPCMD_MODE OTPCMD_ITS OTPCMD_KEYS SB_SIGN_KEY \
    SB_SIGN_OPT OPENSSL_ENVS FIRMWARE_SECURE_VER"

check_dummy_hash() {
    DUMMY_KEY_HASHES=" \
	    fb337ffb16be62fc4a97e62bf80faab1506b5f6e4231d6fec1dd01429ba016e3 \
	    1e436ba092a4a134102ac68489cf64d5978fb28813d348b94331c98194dd7a09 \
	    fcdf0f123e9a4eba4c8fd4f7b375e110c10fe4c4b916bb800c7a27466c5d791a"

    dummy_keys=""
    for key in ${OTPCMD_KEYS}; do
        HASH=`openssl rsa -in ${S}/${key} -pubout -outform der 2>/dev/null \
            | openssl dgst -sha256 -binary | hexdump -ve '1/1 "%.2x"'`
        for dummy in ${DUMMY_KEY_HASHES}; do
            if [ "$dummy" = "$HASH" ]; then
                dummy_keys="${dummy_keys} ${key}"
            fi
        done
    done

    if [ -n "${dummy_keys}" ]; then
        bbwarn "IOT2050 demo signing keys${dummy_keys} are used for OTP\
 provisioning. Replace them before production provisioning."
    fi
}

do_prepare_build[cleandirs] += "${S}/debian"
do_prepare_build() {
    deb_debianize
    mkdir -p ${S}/its
    cp -rPf ${WORKDIR}/its/* ${S}/its/
    mkdir -p ${S}/keys
    ln -f ${WORKDIR}/keys/* ${S}/keys/
    ln -f ${WORKDIR}/make-otpcmd.sh ${S}
    check_dummy_hash

    echo "otpcmd.bin /usr/lib/secure-boot-otp-provisioning/" > \
            ${S}/debian/secure-boot-otp-provisioning.install
}

dpkg_runbuild:append() {
    # remove keys from source archive
    gunzip ${WORKDIR}/${PN}_${CHANGELOG_V}.tar.gz
    tar --delete -f ${WORKDIR}/${PN}_${CHANGELOG_V}.tar ${PN}-${PV}/keys
    gzip ${WORKDIR}/${PN}_${CHANGELOG_V}.tar
}
