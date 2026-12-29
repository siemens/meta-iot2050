# meta - IoT2050 BSP Layer

## Overview

The `meta` layer provides hardware enablement and firmware maintenance for
the Siemens IoT2050 platform.

## Scope & Purpose

- **Hardware Enablement**: Includes the SM device tree and optional host
  EIOFS recipe. The base image builds without SIOS binaries or Cockpit.
- **Minimal Bootable System**: Contains only the essential packages for
  IoT2050 hardware operation.
- **Foundation Layer**: All other feature and variant layers depend on this
  core BSP layer.

## Contents

### Machine Configuration
- `conf/machine/iot2050.conf`: The main machine definition.
- `conf/distro/`: Distribution-specific configurations.

### Recipes
- `recipes-bsp/`: Bootloader (U-Boot) and firmware.
- `recipes-kernel/`: Linux kernel and device trees.
- `recipes-core/images/`: The base image recipe.
- [Firmware Update](recipes-app/iot2050-firmware-update/README.md): BSP service and CLI.
- [Firmware package generator](recipes-devtools/firmware-update-package/README.md):
  optional system update payload for product images.
- `recipes-core/packagegroups/`: Hardware-specific package groups.

### Images
- `iot2050-base-image`: A minimal bootable image with hardware support only.

## Key Features

- ✅ U-Boot bootloader support
- ✅ Linux kernel with IoT2050 device trees
- ✅ Essential firmware and drivers
- ✅ SSH access for remote management
- ✅ Minimal Debian userspace

## Dependencies

- **isar**: The base Isar framework.
- **cip-core**: Security and compliance features.

## Build

To build the minimal base image defined in this layer:
```sh
kas build kas/iot2050.yml
```

## Maintainers

See the top-level `MAINTAINERS` file in the repository root.

## License

MIT License - See `COPYING.MIT` in the repository root.
