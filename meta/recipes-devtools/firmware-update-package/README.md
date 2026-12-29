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
list of `target_boards`. Each binary must match the `0x8c0000`-byte OSPI
region that the updater reads back. `environment` defaults to
`u-boot-initial-env`. All members are flat.
The generator substitutes `@VERSION@` in `version` and `description`. Use
literal values when packaging an independently versioned firmware release.

The generator enforces the updater's limits of 128 files and 64 MiB of
uncompressed file contents per package. This includes `update.conf.json`,
all images, environments and detached signatures. A shared environment
counts once. At `0x8c0000` bytes per image, a package can contain at most
seven images. Split larger sets across multiple packages.

Set `clear_otp_block` for images with the PG2 OTP layout. The generator
clears the slot in a temporary copy before signing and omits this build-only
field from `update.conf.json`. Only use field-update inputs, never provisioning
builds.

The generator omits the detached `.sig` only when **all** targets of an
image are PG1 or PG2 Basic. The default PG2 image also targets PG2 Advanced,
so it is signed. Secure Boot builds still sign the U-Boot FIT for both
generations because they share an SPL that verifies the FIT configuration.

For Trust Center signing, follow the [worker.env format](../../../meta/recipes-devtools/trust-center-credential/files/README.md#expected-workerenv-content).
Use literal values and put comments on separate lines. The generator reads
assignments directly and uses Python's `shlex` for quoted values.

Install `iot2050-firmware-update` **1.2.0-2 or later** on the device before
deploying packages with per-image environments or relying on support for
unsigned PG1 or PG2 Basic updates. Earlier updaters look for the shared
`u-boot-initial-env` and can reject a missing `.sig` during verification.

Run `python3 test_fwu.py` here to test packaging and board selection without
hardware. The test uses the demo signing key, Python `cryptography` and
`packaging`.
