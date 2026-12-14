#
# Copyright (c) Siemens AG, 2019-2026
#
# Authors:
#  Su Baocheng <baocheng.su@siemens.com>
#  Li Hua Qian <huaqian.li@siemens.com>
#
# SPDX-License-Identifier: MIT
#

require recipes-core/images/iot2050-image-base.bb
require recipes-core/images/iot2050-package-selections.inc

DESCRIPTION = "IOT2050 Debian Example Image"

WKS_FILE = "iot2050-example.wks.in"

INITRAMFS_RECIPE ?= "iot2050-initramfs-example"

IMAGE_INITRD = "${INITRAMFS_RECIPE}"
do_image_wic[depends] += "${INITRAMFS_RECIPE}:do_build"

IMAGE_PREINSTALL += " \
    ${IOT2050_DEBIAN_DEBUG_PACKAGES} \
    ${IOT2050_DEBIAN_WIFI_PACKAGES} \
    ${IOT2050_DEBIAN_BT_PACKAGES} \
    ${IOT2050_DEBIAN_ALSA_PACKAGES} \
    ${IOT2050_DEBIAN_MULTIARCH_PACKAGES} \
    ${IOT2050_DEBIAN_COCKPIT_PACKAGES} \
    ${IOT2050_DEBIAN_INDUSTRIAL_PACKAGES} \
    ${IOT2050_DEBIAN_VPN_PACKAGES} \
    "

IMAGE_PREINSTALL += "${@ ' \
    ${IOT2050_DEBIAN_DOCKER_PACKAGES} \
    ' if d.getVar('IOT2050_DOCKER_SUPPORT') == '1' else ''}"

IMAGE_INSTALL += " \
    expand-on-first-boot \
    iot2050-pam-conf \
    iot2050-ssh-conf \
    sshd-regen-keys \
    install-on-emmc \
    iot2050-web-gateway-nginx \
    iot2050-firewall-default \
    iot2050-sysctl-conf \
    iot2050-branding \
    iot2050-firstboot-onboarding \
    iot2050-cockpit-customization \
    iot2050-cockpit-firmware \
    iot2050-cockpit-device-admin \
    iot2050-nm-settings \
    change-root-homedir \
    iot2050-firmware-update \
    ${@ 'firmware-update-package' if d.getVar('QEMU_IMAGE') != '1' else '' } \
    mraa \
    python3-snap7 \
    python3-asyncua \
    ${@ 'board-conf-tools' if d.getVar('QEMU_IMAGE') != '1' else '' } \
    libteec1 \
    optee-client-dev \
    tee-supplicant \
    linux-headers-${KERNEL_NAME} \
    "

python () {
    if d.getVar('IOT2050_HAILO_SUPPORT') == '1':
        msg = """

=================================================================
Building Hailo from source is temporarily disabled.

This is due to a compatibility issue with the Debian 13 base.
To use Hailo features, please use pre-built packages.

For instructions, see the wiki:
https://github.com/siemens/meta-iot2050/wiki/Hailo8
=================================================================

"""
        bb.fatal(msg)
}

IMAGE_INSTALL += " \
    ${@ d.getVar('IOT2050_META_NODE_RED_PACKAGES') if d.getVar('IOT2050_NODE_RED_SUPPORT') == '1' else ''} \
    ${@ d.getVar('IOT2050_META_SM_PACKAGES')       if d.getVar('IOT2050_SM_SUPPORT')       == '1' else ''} \
    ${@ d.getVar('IOT2050_META_HAILO_PACKAGES')    if d.getVar('IOT2050_HAILO_SUPPORT')    == '1' else ''} \
    "
