#
# Copyright (c) Siemens AG, 2020-2026
#
# Authors:
#  Jan Kiszka <jan.kiszka@siemens.com>
#  Li Hua Qian <huaqian.li@siemens.com>
#
# This file is subject to the terms and conditions of the MIT License.  See
# COPYING.MIT file in the top-level directory.
#

PR = "1"
CHANGELOG_V = "${PV}-${PR}"

inherit npm
inherit node-red-module

DESCRIPTION = "A Node-RED node to interact with Siemens S7 PLCs"
