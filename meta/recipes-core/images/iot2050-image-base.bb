#
# Copyright (c) Siemens AG, 2019-2026
#
# Authors:
#  Le Jin <le.jin@siemens.com>
#
# This file is subject to the terms and conditions of the MIT License.  See
# COPYING.MIT file in the top-level directory.
#
require recipes-core/images/meta-packages.inc
require recipes-core/images/efibootguard.inc

# Timestamp used for signing the .efi artifacts
require classes/git-timestamp.bbclass
SOURCE_DATE_EPOCH := "${@get_git_tag_timestamp(d)}"

inherit image

DESCRIPTION = "IOT2050 Debian Base Image"

IMAGE_INSTALL += "${IOT2050_META_PACKAGES}"

IMAGE_PREINSTALL += "libubootenv-tool"

# Make the .wic.img symlink to the .wic file for better backward compatibility
do_deploy() {
    echo "Linking wic img"
    ln -sf ${IMAGE_FULLNAME}.wic ${DEPLOY_DIR_IMAGE}/${IMAGE_FULLNAME}.wic.img
}
