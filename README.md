# META-IOT2050
[![Build](https://github.com/siemens/meta-iot2050/actions/workflows/main.yml/badge.svg)](../../actions)
[![Links](https://github.com/siemens/meta-iot2050/actions/workflows/link-check.yml/badge.svg)](../../actions)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](COPYING.MIT)
[![Docs](https://img.shields.io/badge/docs-index-green)](doc/README.md)


## Overview

![Product Overview](doc/design/res/products.jpg)

![SM Connection](doc/design/res/sm_connection.png)

The Siemens IOT2050 is an industrial-grade Internet of Things (IoT) gateway
designed for edge computing applications. It serves as a versatile platform
for connecting operational technology (OT) with information technology (IT) in
industrial environments.

### Key Features

- Robust design for industrial use
- Powerful processor for edge computing tasks
- Multiple connectivity options (Ethernet, USB, serial interfaces)
- Open Debian based OS for various communication protocols
- Expandable with Arduino and S7-1200 G1 SM

For more information or to purchase, please visit:
[SIMATIC IOT2050 - Siemens SiePortal](https://sieportal.siemens.com/en-us/products-services/10373416?tree=CatalogTree).


This [Isar](https://github.com/ilbers/isar) layer contains recipes,
configuration, and other artifacts specific to the Debian-based IOT2050
product. It is accompanied by a lean core BSP and modular, opt-in layers plus
KAS fragments for feature and variant enablement (e.g., Node-RED, examples, SM,
Hailo AI, etc.).

## Prerequisites

Before building the system, you will need to install Docker on the build host.
For example, under Debian Linux:
```sh
sudo apt install docker.io
```

If you want to run Docker as a non-root user, you need to add your user to the
`docker` group:
```sh
sudo usermod -aG docker $USER   # may need to re-login after
```

To build the example image with EIO subsystem support, which is required for
the IOT2050 SM variant, the EIO firmware & binaries must be downloaded from
[Siemens Industry Online Support](https://support.industry.siemens.com/cs/document/109741799/downloads-for-simatic-iot20x0?dti=0&lc=en-WW)
and extracted to `meta-sm/recipes-app/iot2050-eiofsd/files/bin` before the
building.

## Quick Start

Interactive menu:
```sh
./kas-container menu
```

Or use `kas-container build`:
```sh
# Example image (includes demos, Node-RED, SM)
./kas-container build kas-iot2050-example.yml
```

More composition patterns: [build-config](doc/design/build-config.md#manual-composition)

After the build completes, the final image is located at:
`build/tmp/deploy/images/iot2050/iot2050-image-example-iot2050-debian-iot2050.wic`

To clean the build result:
```sh
./kas-container --isar clean
```

For a more detailed reference, please visit [build-config](doc/design/build-config.md).

## Deploy

### Booting the image from an SD card
Under Linux, insert an unused SD card. Assuming the SD card is assigned the
device `/dev/mmcblk0`, use `dd` to copy the image to it. For example:
```sh
sudo dd if=build/tmp/deploy/images/iot2050/iot2050-image-example-iot2050-debian-iot2050.wic \
    of=/dev/mmcblk0 bs=4M oflag=sync
```

Alternatively, install the `bmap-tools` package and run the following command,
which is generally faster and safer:
```sh
sudo bmaptool copy build/tmp/deploy/images/iot2050/iot2050-image-example-iot2050-debian-iot2050.wic /dev/mmcblk0
```

The example image starts with the IP `192.168.200.1/24` preconfigured on
`eno1`, plus a cellular (4G) connection. You can use SSH to connect to the
system.

The BSP image does not configure the network. If you want to SSH into the
system, you can use the root terminal via UART to configure the IP address
using `ifconfig` and then connect via SSH.

The example image has no preconfigured login: the first boot presents an
onboarding page where you set the hostname and create the first administrator
account. See [first-boot onboarding](doc/design/firstboot-onboarding.md).

### Installing the image on the eMMC (IOT2050 Advanced only)

This installation flow is provided by the example image. It is not available
in the base/minimal image or the SWUpdate image variants.

During the very first boot of the image from an SD card or USB stick, you can
request installation to the eMMC. To do this, press the **USER button** while
the status LED is blinking orange during that first boot. Hold the button for
at least 5 seconds to start the installation.

**NOTE**: All content on the eMMC will be overwritten by this procedure!

The ongoing installation is signaled by a fast-blinking status LED. Wait for
several minutes until the LED stops blinking and the device reboots.
You can safely remove the SD card or USB stick at that point.

To enable automatic installation at build time, run `./kas-container menu`,
select **Example image**, and enable **Automatic installation on eMMC**.
This option is disabled by default and includes `/etc/install-on-emmc` in the
final image when enabled, so no USER button press is needed on first boot.
It is not available for QEMU images. Disabling the option omits the trigger
file but still allows installation using the USER button.

With this option enabled, the image is an installation image rather than a
normal runtime image for SD card or USB use: it automatically installs to
eMMC and then waits with a steady green status LED. On failure, it waits with
a steady red status LED. It does not reboot or continue normal startup.
After success, disconnect power, remove the installation medium, and power
the device on again. The medium remains reusable and starts installation
again on its next boot. Leave this option disabled to use the image normally
from an SD card or USB stick. Booting the installed system from eMMC skips
the copier mode and continues normal startup.

For a non-interactive build, append the corresponding KAS fragment:
```sh
./kas-container build kas-iot2050-example.yml:kas/opt/install-on-emmc.yml
```

The installation can also be triggered automatically by creating the file
`/etc/install-on-emmc` on the vanilla image by mounting it under Linux and
executing, e.g., `touch <mountpoint>/etc/install-on-emmc`.

For the example image, make sure `<mountpoint>` is the Linux rootfs partition
(label `rootfs`). Do not place the file on the EFI partition or on the `BOOT`
partition, because those partitions do not contain `/etc` and will not trigger
the installation.

In other words, for the example image the removable medium contains three
partitions:
- EFI system partition
- `BOOT` partition for EFI Boot Guard
- Linux rootfs partition (`rootfs`)

The trigger file must be created on the `rootfs` partition before the first
boot from that SD card or USB stick.

### Updating the U-Boot firmware

The BSP includes [Firmware Update](meta/recipes-app/iot2050-firmware-update/README.md).
Example, RT and SWUpdate hardware images also ship a firmware tarball in
`/usr/share/iot2050/fwu/`. To inspect and apply the bundled update, run as root:

```sh
iot2050-fwu system inspect
iot2050-fwu system update
```

The existing command for a specific archive remains available:

```sh
iot2050-firmware-update /usr/share/iot2050/fwu/IOT2050-FW-Update-PKG-<Version>.tar.xz
```

### SPI-NOR flash write protection

On IOT2050 devices with Winbond SPI-NOR flash, `enable-flash-wp-on-first-boot.service`
automatically enables WPS-based (Write Protect Selection, SR3 bit 2) write
protection on first boot when WPS is not yet enabled. It locks the full flash
and unlocks only the U-Boot `env` and `env.backup` partitions, protecting the
bootloader regions against accidental writes or corruption while keeping
environment updates working.

During firmware updates, `iot2050-firmware-update` automatically unlocks the
affected locked ranges before flashing and re-locks them afterward.

#### Checking write protection status

Load the on-demand `iot2050_flash_wp` kernel module and inspect its sysfs
interface:

```sh
sudo modprobe iot2050_flash_wp
sudo cat /sys/kernel/iot2050_flash_wp/wps
sudo cat /sys/kernel/iot2050_flash_wp/block_locked
```

When properly configured on a 16 MiB flash, `wps` reports `1` and
`block_locked` reports the locked regions surrounding `env` (`0x680000`,
128 KiB) and `env.backup` (`0x6a0000`, 128 KiB), for example:

```text
0x0 0x680000
0x6c0000 0x940000
```

#### Re-enabling write protection

If write protection is found disabled or incomplete:

- **When `wps` is `0`** (for example, disabled manually or cleared by an older
  bootloader): re-run the enablement script directly:

  ```sh
  sudo /usr/share/enable-flash-wp/enable-flash-wp.sh
  ```

- **When `wps` is `1` but protected blocks are unlocked**: re-lock the full
  flash and unlock only `env` and `env.backup` (verify partition offsets in
  `/proc/mtd` if your flash layout differs):

  ```sh
  sudo modprobe iot2050_flash_wp
  sudo sh -c 'echo 1 > /sys/kernel/iot2050_flash_wp/global_lock'
  sudo sh -c 'echo "0x680000 0x20000" > /sys/kernel/iot2050_flash_wp/block_unlock'
  sudo sh -c 'echo "0x6a0000 0x20000" > /sys/kernel/iot2050_flash_wp/block_unlock'
  sudo cat /sys/kernel/iot2050_flash_wp/block_locked
  ```

Note: If hardware write-protect jumper `X1500` is set to pins 1-2 with `SRP=1`,
changing `wps` is blocked by hardware (`EACCES`). Temporarily move `X1500` to
pins 2-3 to modify `wps`.

### Selecting a boot device

By default, the boot loader will pick the first bootable device. If that device
may no longer fully start, you can select an alternative boot device in the
U-Boot shell. Attach a USB-UART adapter to X14, connect it to a host PC and open
a terminal program on that port. Reset the device and interrupt the boot when it
counts down ("Hit any key to stop autoboot"). Then type

```shell
=> setenv boot_targets mmc0
=> run bootcmd
```

to boot from the microSD card. Use `usb0` for the first USB mass storage device.

NOTE: This selection is not persistent. The boot loader will fall back to its
default boot order after reset.

## Images & Features Matrix
Legend: ✅ = implicit / already included in example image & SWUpdate images, ➕ = optional fragment, 🧩 = descriptor (top-level KAS file)
| Type / Feature | Default Contents / Purpose | How to Enable / Build | Extends With |
|----------------|-----------------------------|-----------------------|--------------|
| 🧩 Example image | Demos, Node-RED, SM variant bundled | `kas-iot2050-example.yml` | Hailo, LXDE, Docker, SDK, secure boot, QEMU |
| 🧩 Example image (SWUpdate A/B) | Example image + dual rootfs (A/B) | `kas-iot2050-swupdate.yml` | Same as example (larger footprint) |
| 🧩 Example image (minimal HW enablement) | Core BSP only; lean EFI baseline | `kas/iot2050.yml` | `example.yml`, `node-red.yml`, `sm.yml`, others |
| 🧩 Boot firmware descriptor | TF-A, OP-TEE, U-Boot, SPL artifacts (no rootfs) | `kas-iot2050-boot.yml` | Secure boot (signing), provisioning |
| 🧩 Firmware update package | Boot chain update bundle (.tar.xz) for field updates | `kas-iot2050-fwu-package.yml` | N/A |
| QEMU descriptor | Emulated target config | Chain `:kas-iot2050-qemu.yml` after image | Adds on top of minimal or example |
| ✅ Example demos (fragment) | Reference apps & sample content | [`example.yml`](kas/opt/example.yml) or implicit | Combine with minimal image |
| ✅ Node-RED (fragment) | Flow runtime + curated nodes | [`node-red.yml`](kas/opt/node-red.yml) or implicit | Combine with minimal image |
| ✅ SM variant (fragment) | Sensors, extended IO services | [`sm.yml`](kas/opt/sm.yml) or implicit | Combine with minimal image |
| ➕ Hailo AI (fragment) | Hailo8 runtime & integration | [`hailo.yml`](kas/opt/hailo.yml) | Demos, minimal, example |
| ➕ LXDE desktop (fragment) | Lightweight desktop environment | [`lxde.yml`](kas/opt/lxde.yml) | GUI builds (example/minimal) |
| ➕ Docker / containers (fragment) | Container runtime & helpers | [`docker.yml`](kas/opt/docker.yml) | Example/minimal variants |
| ➕ SDK (fragment) | Cross-toolchain + sysroot | [`sdk.yml`](kas/opt/sdk.yml) or menu | Example/SWUpdate builds |
| ➕ QEMU (fragment usage) | Emulation add-on (alternate view) | `:kas-iot2050-qemu.yml` | Minimal or example builds |

See also composition reference: [build-config](doc/design/build-config.md#image-types-choices--glossary).

*Note:* Boot firmware & firmware update descriptors build only boot chain
components (no rootfs image). Combine image descriptors separately when you
need full system images.

Additional infrastructure / reproducibility / provisioning fragments (RT
kernel, package locking, RPMB setup, upstream kernel, mirror override): see
[Fragment Catalog](doc/design/fragment-catalog.md).

## Documentation

Index landing page: [docs index](doc/README.md).

For the complete architecture rationale and migration, see:
[layer-architecture](doc/design/layer-architecture.md).


## License

MIT – see [COPYING.MIT](COPYING.MIT)
