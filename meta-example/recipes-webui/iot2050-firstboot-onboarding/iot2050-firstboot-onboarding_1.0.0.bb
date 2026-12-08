#
# Copyright (c) Siemens AG, 2026
#
# Authors:
#  Li Hua Qian <huaqian.li@siemens.com>
#
# SPDX-License-Identifier: MIT

PR = "1"
CHANGELOG_V = "${PV}-${PR}"

inherit dpkg-raw

DESCRIPTION = "IOT2050 first-boot onboarding web service"

DEBIAN_DEPENDS = "cockpit, iot2050-branding, iot2050-cockpit-customization, iot2050-pam-conf, iot2050-web-gateway-nginx, nodejs, passwd, python3, systemd"

SRC_URI = " \
    file://iot2050-firstboot-onboarding.service \
    file://nginx.service.d/zz-iot2050-firstboot-onboarding.conf \
    file://iot2050-firstboot-onboarding.js \
    file://iot2050-firstboot-onboarding-launcher \
    file://iot2050-firstboot-apply-user.py \
    file://postinst \
    file://prerm \
    file://postrm \
    file://www/index.html \
    file://www/app.css \
    file://www/app.js \
    file://www/favicon.ico \
    file://www/locale.js \
    file://i18n/catalog.json \
    file://i18n/generate-po-bundles.py \
    "

do_install() {
    build_year="$(date +%Y)"

    install -d -m 755 ${D}/usr/lib/systemd/system
    install -m 644 ${WORKDIR}/iot2050-firstboot-onboarding.service ${D}/usr/lib/systemd/system/

    install -d -m 755 ${D}/usr/lib/systemd/system/nginx.service.d
    install -m 644 ${WORKDIR}/nginx.service.d/zz-iot2050-firstboot-onboarding.conf \
        ${D}/usr/lib/systemd/system/nginx.service.d/

    install -d -m 755 ${D}/usr/lib/iot2050/onboarding
    install -m 755 ${WORKDIR}/iot2050-firstboot-onboarding.js ${D}/usr/lib/iot2050/onboarding/
    install -m 755 ${WORKDIR}/iot2050-firstboot-apply-user.py ${D}/usr/lib/iot2050/onboarding/

    install -d -m 755 ${D}/usr/share/iot2050-firstboot-onboarding
    sed "s/@BUILD_YEAR@/${build_year}/g" ${WORKDIR}/www/index.html > ${D}/usr/share/iot2050-firstboot-onboarding/index.html
    chmod 0644 ${D}/usr/share/iot2050-firstboot-onboarding/index.html
    install -m 644 ${WORKDIR}/www/app.css ${D}/usr/share/iot2050-firstboot-onboarding/
    install -m 644 ${WORKDIR}/www/app.js ${D}/usr/share/iot2050-firstboot-onboarding/
    install -m 644 ${WORKDIR}/www/locale.js ${D}/usr/share/iot2050-firstboot-onboarding/
    install -m 644 ${WORKDIR}/www/favicon.ico ${D}/usr/share/iot2050-firstboot-onboarding/favicon.ico
    ln -s /usr/share/iot2050/branding/logo/sie-logo-petrol-rgb.svg \
        ${D}/usr/share/iot2050-firstboot-onboarding/siemens-logo.svg
    PYTHONDONTWRITEBYTECODE=1 python3 -B ${WORKDIR}/i18n/generate-po-bundles.py \
        --source ${WORKDIR}/i18n/catalog.json \
        --output-dir ${D}/usr/share/iot2050-firstboot-onboarding

    install -d -m 755 ${D}/usr/bin
    install -m 755 ${WORKDIR}/iot2050-firstboot-onboarding-launcher ${D}/usr/bin/iot2050-firstboot-onboarding
}
