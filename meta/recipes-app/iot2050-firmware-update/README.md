# IOT2050 Firmware Update 2.0

The BSP installs `iot2050-fwu` and `iot2050-fwu.service`. Run the CLI as root
on the device. The service manages system bootloader updates and rollback,
SM controller updates and module updates. It accepts one write at a time
across the CLI, Cockpit and local gRPC clients. A concurrent write returns
`RESOURCE_EXHAUSTED` immediately. A completed update can be followed by
another update before reboot if the target hardware is ready.

```sh
iot2050-fwu capabilities
iot2050-fwu system inspect /path/to/update.tar.xz
iot2050-fwu system update /path/to/update.tar.xz
iot2050-fwu system rollback
iot2050-fwu controller inspect
iot2050-fwu controller update
iot2050-fwu module inspect
iot2050-fwu module update --slot 1 --chip-a a.bin --chip-b b.bin
iot2050-fwu status
iot2050-fwu history
```

**Keep power connected throughout an update.** The CLI prints an operation
UUID before submitting a write. After a disconnect, run `iot2050-fwu status
<uuid>` to check that specific operation. `status` without an ID selects the
latest operation, which may belong to another user. The service keeps ten
results across restarts. `INTERRUPTED` means the hardware outcome is unknown.
Check the device before retrying. See `journalctl -u iot2050-fwu` for logs.

Omitting the system package selects the bundled archive, if installed.
Each normal system update replaces the previous rollback backup. The
`--backup-dir` option selects an existing or new directory under a trusted,
root-owned path; use the same directory for rollback. Backups from older
releases without a matching `.tar.json` integrity record cannot be restored.

On SM hardware, `controller update` checks the bundled MAP3 image against
its metadata and skips an up-to-date controller. If damaged MAP3 firmware
prevents EIOFS from reporting the current version, the command still writes
the verified bundled image to recover the controller. You can also specify
a trusted 1 MiB controller binary explicitly. Module inspection and writes
start the host EIOFS daemon on demand. Supply chip A, B or both. A is
written first, and `status` reports the individual results if B fails.

## Compatibility

The system commands below retain their original syntax and exit codes,
including `1` on successful legacy rollback. `iot2050-fwu` uses `0` for
success. `iot2050-module-firmware-update -s 1 -fwa a.bin -fwb b.bin` and
`iot2050-eio fwu controller [firmware.bin]` also use the same service.
Install matching client and server packages together. For gRPC migration,
see the [Firmware Center design](../../../doc/design/firmware-center.md).

## System Firmware Update Package

The tool uses a `.tar.xz` compressed tarball as the standard update package.
This package must contain the following files:

- **Firmware Binary**: The bootloader image to be flashed (e.g., `iot2050-pg2-image-boot.bin`).
  Each image must be exactly `0x8c0000` bytes to match the OSPI readback region.
- **`update.conf.json`**: A JSON file that defines metadata and rules for the
  update, such as target board compatibility and version requirements.
- **`u-boot-initial-env`** (or the file named by a firmware entry's optional
  `environment` field): A text file containing the default U-Boot
  environment variables.
- **`<firmware-name>.sig`**: A detached signature for the firmware binary.
  See [On-Device Verification](#on-device-verification) for board requirements.

Install `iot2050-firmware-update` 2.0.0 or later before using per-image
environments or unsigned PG1 and PG2 Basic packages. Earlier versions can
ignore `environment` and require a signature on these boards.

## Usage

The tool provides several command-line options for different update scenarios.

### Standard Update

To perform a standard update, simply provide the path to the firmware package:

```sh
iot2050-firmware-update <firmware-package>.tar.xz
```

The service assembles the U-Boot environment and runs `mkenvimage` for the
environment partitions before backing up the current firmware or writing to
flash. If conversion fails, the existing rollback backup and flash contents
remain unchanged. The service reads back both `env` and `env.backup` and
compares each copy with the image prepared for its partition size. Flash
retries reuse the prepared images and the original rollback backup.

The service owns the update inputs once it acknowledges the operation.
Closing the client stops live output and leaves the worker running.

### Key Features and Options

- **Rollback (`-b`, `--rollback`)**:
  Rolls back to the previously backed-up firmware version.

  ```sh
  iot2050-firmware-update -b
  ```

- **Preserve U-Boot Environment (`-p`, `--preserve_list`)**:
  Preserves a comma-separated list of U-Boot environment variables during the
  update. This is useful for retaining settings like `boot_targets` and
  `watchdog_timeout_ms`.

  ```sh
  iot2050-firmware-update -p "boot_targets,watchdog_timeout_ms" <firmware-package>.tar.xz
  ```

- **Reset U-Boot Environment (`-r`, `--reset`)**:
  Resets all U-Boot environment variables to the defaults specified in the
  initial environment file selected for the board.

- **Force Update (`-f`, `--force`)**:
  Writes a raw `0x8c0000`-byte image without package verification, board
  compatibility checks or a backup. This is a powerful feature
  intended for development and debugging purposes only. Use with extreme
  caution, as it can render the device unbootable if an incorrect or corrupt
  firmware is used.

  ```sh
  iot2050-firmware-update -f <firmware>.bin
  ```

- **Skip signature verification (`--no-verify`)**:
  Skips signature verification for a trusted local package. This is unsafe for
  firmware from an untrusted source and cannot be combined with `--force`.

## Secure Firmware Update

For production environments, it is critical to ensure that only trusted firmware
can be installed. The tool supports a secure update process based on RSA digital
signatures.

The core concept is:
1.  **Downstream Signing**: The firmware binary is signed offline by the
    developer or a build system using a private RSA key.
2.  **On-Device Verification**: The `iot2050-firmware-update` tool uses a
    corresponding public key, pre-installed on the device, to verify the
    firmware's signature before flashing.


### Security Model

The security of the firmware update process relies on a chain of trust established
by a public/private key pair.

```
┌─────────────────────────┐
│  Trusted Signing Key    │
│  (Your Private Key)     │
└───────────┬─────────────┘
            │ Signs firmware hash
            ▼
┌─────────────────────────┐
│  Firmware Binary        │
│  + Signature File       │
└───────────┬─────────────┘
            │ Distributed to devices
            ▼
┌─────────────────────────┐
│  IOT2050 Device         │
│  (Has Public Key)       │
│  Verifies signature     │
└─────────────────────────┘
```

### Key Management

- **Private Key:** Must be kept secret and stored securely (e.g., in an HSM or
  a secure vault). Compromise of the private key allows an attacker to sign
  malicious firmware.
- **Public Key:** Must be securely provisioned into the IOT2050 base image in
  a read-only filesystem to prevent tampering. This key establishes the chain
  of trust.


### Signing the Firmware

The signing process is performed by the "downstream" user (the developer or
organization building the final firmware). It is not performed on the IOT2050
device itself.

#### Prerequisites

- **Signing Infrastructure**: A tool or service capable of creating RSA
  signatures from a hash. This could be the `openssl` command-line tool, a
  cloud-based Key Management Service (KMS), or a Hardware Security Module (HSM).
- **RSA Key Pair**: A private key for signing and its corresponding public key
  for verification. The public key must be deployed on the IOT2050 device.

#### Generating an RSA Key Pair

If you don't have a key pair, generate one using OpenSSL:

```sh
# Generate a 4096-bit RSA private key
openssl genpkey -algorithm RSA -out private.key -pkeyopt rsa_keygen_bits:4096

# Extract the public key from the private key
openssl rsa -pubout -in private.key -out public.key
```

#### Signing Process

The fundamental signing process involves creating a digital signature of the
firmware binary's hash. While this can be done with various tools, including
Hardware Security Modules (HSMs) or other signing services, the following
example uses `openssl`.

**Example using OpenSSL:**

1.  **Calculate the SHA-512 Hash of the firmware binary**:
    ```sh
    openssl dgst -sha512 -binary -out firmware.bin.hash firmware.bin
    ```

2.  **Sign the hash with the private key**:
    ```sh
    openssl pkeyutl -sign -inkey private.key -pkeyopt digest:sha512 -in firmware.bin.hash -out firmware.bin.sig
    ```

Add the resulting `firmware.bin.sig` alongside `firmware.bin` in the update
package.

### On-Device Verification

Package verification is enabled by default. The `--no-verify` option explicitly
disables it for a trusted local package.

With verification enabled, the updater checks the selected image as follows:

| Device | Missing `.sig` | Valid `.sig` | Invalid `.sig` or missing key with `.sig` present |
| --- | --- | --- | --- |
| PG1 Basic and Advanced | Allow, report verification skipped | Verify and proceed | Reject |
| PG2 Basic | Allow, report verification skipped | Verify and proceed | Reject |
| PG2 Advanced (including Rev, M.2 and SM) and all other devices | Reject | Verify and proceed | Reject |

The default PG2 image covers both Basic and Advanced devices and ships with
a signature. When an unsigned image is accepted, the updater cannot confirm
its origin. Use only packages from a trusted source. These rules concern the
detached update signature. SPL verifies the U-Boot FIT separately in Secure
Boot builds.

#### Prerequisites

The public key (`public.key`) corresponding to the signing key must be installed
on the device at the following location:

`/usr/share/iot2050/fwu/public.key`

This key should be deployed to the device as part of the base OS image to ensure
it is trusted.

#### Verification Command

To run an update with signature verification, omit `--no-verify`:

```sh
iot2050-firmware-update <firmware-package>.tar.xz
```

When the selected image has a signature, the tool will perform these steps:
1.  Extract the firmware binary and its `.sig` file from the package.
2.  Load the public key from `/usr/share/iot2050/fwu/public.key`.
3.  Use the public key to verify that the signature in the `.sig` file matches
    the calculated hash.

If the signature is invalid or the public key is unavailable, the tool aborts
before flashing.

## Terminology

- **FWU:** Firmware Update
- **HSM:** Hardware Security Module

## References

- [PKCS#1 v2.2: RSA Cryptography Standard](https://www.rfc-editor.org/rfc/rfc8017)
- [OpenSSL Documentation](https://www.openssl.org/docs/)
