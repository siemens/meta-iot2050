# Firmware Center and Firmware Update 2.0

The host BSP installs `iot2050-fwu.service` and `iot2050-fwu`. System, EIO
controller and EIO module writes share the root-only Unix socket
`/run/iot2050-firmware/firmware.sock`. Cockpit is optional. See the
[CLI guide](../../meta/recipes-app/iot2050-firmware-update/README.md) and
[protobuf API](../../meta/recipes-app/iot2050-firmware-update/files/gRPC/iot2050-firmware.proto).

## Architecture

```mermaid
flowchart TB
  subgraph Clients["Clients"]
    subgraph Example["meta-example (optional)"]
      Browser["Browser UI<br/>firmware.js"]
      Helper["firmware-center.py<br/>(cockpit.spawn, superuser: require)"]
      Staging["Private Staging Store<br/>/var/lib/iot2050-cockpit-firmware/staging<br/>+ GC timer"]
      Browser -->|JSON / IPC| Helper
      Helper <-->|tokens & SHA-256| Staging
    end

    subgraph BSPCLI["meta (BSP CLI)"]
      CLI["iot2050-fwu<br/>legacy: iot2050-firmware-update,<br/>iot2050-module-firmware-update"]
    end

    subgraph SMClients["meta-sm (optional)"]
      Monitor["iot2050-eio-fwu-monitor.service"]
      EioCLI["iot2050-eio fwu controller"]
      EioCLI -->|exec| CLI
    end

    Local["Local root gRPC clients"]
  end

  Sock["/run/iot2050-firmware/firmware.sock<br/>root-only (0700) · gRPC iot2050.firmware.v2.Firmware"]

  Helper --> Sock
  CLI --> Sock
  Monitor -->|Inspect| Sock
  Local --> Sock

  subgraph Service["meta (BSP) — iot2050-fwu.service"]
    Servicer["fwu_service.py<br/>GetCapabilities · Inspect · Update<br/>Rollback · GetStatus · ListOperations<br/>(snapshots local input files)"]
    Ops["fwu_operations.py<br/>Single device-wide writer lock<br/>1-worker executor · in-memory progress"]
    DB[("operations.db<br/>/var/lib/iot2050-firmware/<br/>admission & final snapshots<br/>10 recent results · UUID dedup")]

    Sys["fwu_system.py<br/>+ shared fwu_package.py"]
    Ctrl["fwu_controller.py"]
    Mod["fwu_module.py"]

    Servicer --> Ops
    Ops <--> DB
    Ops --> Sys
    Ops --> Ctrl
    Ops --> Mod
    Servicer -.->|Inspect| Sys
    Servicer -.->|Inspect| Ctrl
    Servicer -.->|Inspect| Mod
  end

  Sock --> Servicer

  subgraph Targets["Hardware & Host Services"]
    OSPI["OSPI / MTD / U-Boot env<br/>+ /root/.rollback_fw"]
    MAP3["libflashrom<br/>SM MAP3 controller<br/>(bundled map3-fw.bin or 1 MiB file)"]
    EIOFS["iot2050-eiofsd.service (on demand)<br/>/eiofs/controller/slot1..6<br/>(Chip A then Chip B)"]
  end

  Sys --> OSPI
  Ctrl --> MAP3
  Mod --> EIOFS
```

## Operation lifecycle

1. Call `GetCapabilities` for supported targets and the bundled system
   package name. `Inspect` checks a package, the system rollback archive,
   controller firmware or module slots. The service selects the board's
   signature policy. Module inspection and update can start the host EIOFS
   daemon. The base image needs no EIO binaries.
2. Generate a UUID **before** calling `Update` or `Rollback`. Save it even
   if the first reply never arrives. Supply absolute local file paths.
   System and controller accept one default component or use the bundled
   file. A module requires a slot from 1 to 6 and one or both chips.
   Only system packages accept preservation, backup and verification options.
3. One writer acquires the lock without waiting. A concurrent write returns
   `RESOURCE_EXHAUSTED`. During input preparation, `GetStatus` by UUID
   reports `RUNNING` with stage `preparing-inputs`. This temporary status
   disappears if validation fails and is excluded from history. The service
   records admission after copying the inputs and starts the worker before
   sending the first `RUNNING` stream reply. A dropped or
   slow stream cannot stop the worker. Each stream reports progress for
   that request and ends with its result. Module writes run A then B under
   the same lock. A failure reports which chips completed.
4. After a disconnect, use `GetStatus` with the original UUID. An empty ID
   selects the latest operation across all clients. Never resubmit a write
   to check its outcome. `ListOperations` returns the ten most recent
   operations. A reboot request is advisory and does not block a later write.

```mermaid
sequenceDiagram
  participant C as Client (CLI / Cockpit helper)
  participant S as fwu_service
  participant O as fwu_operations
  participant D as operations.db
  participant W as Worker & Backend

  C->>C: Generate & save UUID
  C->>S: Update / Rollback(uuid, local paths)
  S->>O: Acquire single writer lock (non-blocking)
  alt Writer lock busy
    O-->>C: RESOURCE_EXHAUSTED
  else Lock acquired
    O->>D: Check UUID unused (else ALREADY_EXISTS)
    O->>O: Mark preparing-inputs (visible to GetStatus)
    O->>S: Copy & validate local inputs
    O->>D: Persist RUNNING admission (keep 10 latest)
    O->>W: Start background worker
    O-->>C: Stream RUNNING (acknowledgement)
    Note over C,W: Client disconnect only stops stream; worker keeps running
    W-->>C: Stream progress updates (best-effort)
    W->>O: Complete (SUCCEEDED / FAILED)
    O->>D: Persist final snapshot
    O-->>C: Stream final OperationStatus
  end
  Note over C,D: Reconnect / reload recovery (never resubmit)
  C->>S: GetStatus(uuid)
  S->>O: Lookup in-memory or persisted status
  O-->>C: RUNNING / SUCCEEDED / FAILED / INTERRUPTED
```

The service stores start and final snapshots in
`/var/lib/iot2050-firmware/operations.db`. Older operations retain only
their UUID for duplicate rejection. A surviving `RUNNING` record becomes
`INTERRUPTED` on restart. No write resumes automatically. Progress stays
in memory and is logged to the journal; the API does not replay logs.
If the final database write fails, the worker retains the result in memory.
Each new write request retries that database write first. While storage is
unavailable the service rejects new writes with `UNAVAILABLE`.

## Cockpit

`firmware.js` invokes `/usr/lib/iot2050/cockpit-firmware/firmware-center.py`
through `cockpit.spawn` with `superuser: require`. The helper manages private
upload tokens, checks size and SHA-256 on reuse, and accepts only bundled or
staged inputs for updates. It closes its stream after acknowledgement and
removes uploaded copies. A timer collects abandoned uploads. The page keeps
the operation ID in session storage and queries the service on reconnect.
If the helper is still checking inputs before submission, the page retries
the lookup for up to 35 seconds with write and reboot controls disabled.

## Migration from V01.06.04

The original system and module commands retain their CLI syntax. The
`iot2050-firmware-update` package owns both commands and replaces
`iot2050-module-firmware-update`. Supply the SM EIO manager and Cockpit
plugin in the same APT transaction as FWU on systems using them. If only
FWU is available, APT may remove older incompatible clients and their
dependents. Check the proposed removals before confirming the upgrade.
Remove any development packages for `iot2050-fwmgr`,
`iot2050-firmware-backend-sm` and `iot2050-firmware-common` from image lists.

Controller clients using `eiomanager.EIOManager/CheckFWU` or `UpdateFirmware`
must migrate to `iot2050.firmware.v2.Firmware/Inspect` or `Update` with
`EIO_CONTROLLER`. The new service accepts a local path instead of firmware
bytes. EIO configuration, time synchronization and event APIs remain in EIO
Manager. The old development system and module RPCs, including `WatchLogs`,
are removed. Regenerate bindings from the v2 proto before deploying clients.

## Development

With Debian `protobuf-compiler` and `protobuf-compiler-grpc`, run this from
`meta/recipes-app/iot2050-firmware-update/files`:

```sh
protoc -I. --python_out=. --pyi_out=. --grpc_python_out=. \
    --plugin=protoc-gen-grpc_python=/usr/bin/grpc_python_plugin \
    gRPC/iot2050-firmware.proto
```

From the repository root, run the CPU-only tests with Python `grpcio`,
`protobuf`, `cryptography` and `packaging` installed, and Node.js 18 or later:

```sh
python3 meta/recipes-devtools/firmware-update-package/test_fwu.py
python3 meta/recipes-app/iot2050-firmware-update/test_service.py
node --test meta-example/recipes-webui/iot2050-cockpit-firmware/test_firmware.js
```

For an upgrade test on an internal DUT build, set `BUILD_ID="V01.06.04"`
in the disposable test root's `/etc/os-release` before starting the service.
Use a release ID appropriate for the package's `target_os` constraint. Verify
the host's original `BUILD_ID` remains unchanged when discarding the overlay.
