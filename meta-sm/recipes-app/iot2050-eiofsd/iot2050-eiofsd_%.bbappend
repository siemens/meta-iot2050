# SPDX-License-Identifier: MIT
# Keep the predownloaded SIOS files optional for public builds.
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"
SRC_URI += "${@' '.join('file://bin/' + name for name in \
    ('iot2050-eiofsd', 'map3-fw.bin', 'firmware-version') \
    if bb.utils.which(d.getVar('FILESPATH'), 'bin/' + name))}"
