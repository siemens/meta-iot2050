# Binaries for EIO subsystem

At the moment, there are below binaries for EIO subsystem:

- `iot2050-eiofsd`: EIO FUSE filesystem daemon.
- `map3-fw.bin`: EIO controller firmware.
- `firmware-version`: EIO firmware update control file.

For full SM support, provide these files before building. The SM append
passes them to the BSP recipe. Missing inputs produce warnings only when
building EIOFS. A product layer can supply the same `file://bin/...` inputs
and add `iot2050-eiofsd` to `IMAGE_INSTALL` without the SM applications.
On a fresh install the host unit is disabled. EIO applications can require it;
the FWU service starts it on demand for module operations.
