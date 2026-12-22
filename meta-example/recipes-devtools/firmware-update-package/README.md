# Firmware update inputs

`do_prepare_firmware` stages the images and initial environments in
`${S}/firmware/` before ISAR creates the Debian source package. By default
it depends on `u-boot-iot2050:do_deploy`. A downstream `.bbappend` can
replace that task, its `[depends]` flag and `files/update.conf.json.tmpl`
without replacing the Debian packaging or signing steps. The task's
`[cleandirs]` flag creates a fresh input directory on each execution.

For example, a layer supplying prebuilt files can extend `FILESEXTRAPATHS`,
provide a matching template and use:

```bitbake
SRC_URI += "file://my-board.bin file://u-boot-initial-env"
do_prepare_firmware[depends] = ""
do_prepare_firmware() {
    install -m 0644 ${WORKDIR}/my-board.bin ${WORKDIR}/u-boot-initial-env ${S}/firmware/
}
```

Each `firmware` entry names a staged U-Boot binary and a nonempty, disjoint
list of `target_boards`. `environment` defaults to `u-boot-initial-env`.
Only use per-image environments with an updater that supports this field;
older updaters always look for the shared filename. All members are flat.
The generator substitutes `@VERSION@` in `version` and `description`. Use
literal values when packaging an independently versioned firmware release.

Set `clear_otp_block` for images with the PG2 OTP layout. The generator
clears the slot in a temporary copy before signing and omits this build-only
field from `update.conf.json`. Every listed binary gets a detached signature.
Only use field-update inputs, never provisioning builds.

Run `python3 test_fwu.py` here to test packaging and board selection without
hardware. The test uses the demo signing key, OpenSSL, Python `cryptography`
and `packaging`.
