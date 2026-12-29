# Copyright (c) Siemens AG, 2026
# SPDX-License-Identifier: MIT
"""The device-wide firmware update endpoint. Only a worker writes hardware."""

from contextlib import ExitStack
import os
from pathlib import Path
import stat
import tempfile

import grpc

import fwu_controller as controller
import fwu_module as module
import fwu_system as system
from fwu_client import MAX_FILE_SIZE
from fwu_operations import RequestError, UpdateFailed
from gRPC import iot2050_firmware_pb2 as pb
from gRPC.iot2050_firmware_pb2_grpc import FirmwareServicer

FW_DIR = Path('/usr/share/iot2050/fwu')
SYSTEM_ERRORS = {
    3: ('backup-failed', 'Firmware backup failed'),
    4: ('rollback-failed', 'Firmware rollback failed'),
    5: ('flashing-failed', 'Firmware flashing or readback failed'),
    7: ('firmware-incompatible', 'The firmware package is not compatible with this device'),
    9: ('missing-signature', 'The firmware signature is missing'),
    10: ('missing-key', 'The firmware verification key is unavailable'),
    11: ('bad-signature', 'The firmware signature is invalid'),
}


def is_sm():
    try:
        compatible = Path('/sys/firmware/devicetree/base/compatible').read_bytes()
        return b'siemens,iot2050-advanced-sm' in compatible.split(b'\0')
    except OSError:
        return False


def default_package():
    return max((p for p in FW_DIR.glob('IOT2050-FW-Update-PKG-*.tar.xz')
                if p.is_file() and not p.is_symlink()), default=None)


def require(condition, message):
    if not condition:
        raise RequestError(grpc.StatusCode.INVALID_ARGUMENT, message)


def snapshot(source, destination):
    """Keep inputs independent of the submitting process and its staging area."""
    require(os.path.isabs(source), 'Expected an absolute firmware path')
    try:
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as src:
            info = os.fstat(fd)
            require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= MAX_FILE_SIZE,
                    'Expected a nonempty regular firmware file of at most 64 MiB')
            with destination.open('xb') as out:
                while chunk := src.read(1024 * 1024):
                    require(out.tell() + len(chunk) <= info.st_size, 'Firmware file changed')
                    out.write(chunk)
                require(out.tell() == info.st_size, 'Firmware file changed')
    except FileNotFoundError as exc:
        raise RequestError(grpc.StatusCode.NOT_FOUND, 'Firmware input not found') from exc
    except OSError as exc:
        raise RequestError(grpc.StatusCode.FAILED_PRECONDITION,
                           'Firmware input is unavailable') from exc
    return destination


def backup_directory(path):
    try:
        if path:
            require(os.path.isabs(path), 'Expected an absolute backup directory')
            system.validate_backup_dir(Path(system.resolve_rollback_path(path)).parent,
                                       allow_custom=True)
        return system.validate_backup_dir(path, allow_custom=True)
    except ValueError as exc:
        raise RequestError(grpc.StatusCode.INVALID_ARGUMENT, str(exc)) from exc


def inputs(request, resources, inspecting=False):
    target = request.target
    require(target in (pb.SYSTEM, pb.EIO_MODULE, pb.EIO_CONTROLLER), 'Invalid target')
    if target != pb.SYSTEM and not is_sm():
        raise RequestError(grpc.StatusCode.FAILED_PRECONDITION, 'SM hardware required')
    paths = {image.component: image.path for image in request.images}
    require(len(paths) == len(request.images), 'Duplicate component')
    if target == pb.EIO_MODULE:
        require(request.slot in module.SLOTS or (inspecting and request.slot == 0),
                'Module slot must be between 1 and 6')
        if inspecting:
            require(not paths, 'Module inspection accepts a slot only')
        else:
            require(paths and paths.keys() <= {pb.CHIP_A, pb.CHIP_B}, 'Specify chip A, B or both')
        if not module.available():
            raise RequestError(grpc.StatusCode.FAILED_PRECONDITION, 'EIOFS is not installed')
    else:
        require(request.slot == 0 and paths.keys() <= {pb.COMPONENT_DEFAULT},
                'Only modules accept slots and chip selection')
        if not paths:
            if target == pb.EIO_CONTROLLER:
                if inspecting:
                    return {}
                source = controller.EIO_FWU_MAP3_FW_BIN
            else:
                source = default_package()
            if not source or not Path(source).is_file():
                raise RequestError(grpc.StatusCode.NOT_FOUND, 'No bundled firmware package')
            paths[pb.COMPONENT_DEFAULT] = source
    directory = Path(resources.enter_context(tempfile.TemporaryDirectory(prefix='fwu-')))
    return {key: snapshot(path, directory / str(key)) for key, path in paths.items()}


def prepare_update(request, resources):
    opts = request.system_options
    require(request.target == pb.SYSTEM or not request.HasField('system_options'),
            'System options require a system update')
    require(not (opts.reset and opts.preserve_list), 'Cannot reset and preserve variables')
    require(all(name.strip() for name in opts.preserve_list), 'Empty environment variable name')
    require(not (opts.no_backup and opts.backup_dir), 'Conflicting backup options')
    if opts.force:
        require(request.images and not (opts.no_backup or opts.backup_dir or opts.no_verify
                                        or opts.reset or opts.preserve_list),
                'Force requires a raw image and no package options')
    paths = inputs(request, resources)
    backup = backup_directory(opts.backup_dir)

    def execute(progress):
        if request.target == pb.EIO_MODULE:
            return module.update(request.slot, paths, progress)
        path = paths[pb.COMPONENT_DEFAULT]
        if request.target == pb.EIO_CONTROLLER:
            try:
                return controller.update(path, not request.images, progress)
            except controller.UpgradeError as exc:
                raise UpdateFailed('controller-update-failed', str(exc)) from exc
        try:
            if opts.force:
                return system.force_update_firmware(path, progress)
            return system.update_firmware(
                path, backup, list(opts.preserve_list), opts.reset, progress,
                backup=not opts.no_backup, verify_package=not opts.no_verify,
            )
        except system.UpgradeError as exc:
            code, message = SYSTEM_ERRORS.get(exc.code, ('operation-failed', 'Firmware operation failed'))
            raise UpdateFailed(code, str(exc).strip() or message) from exc

    return execute


def prepare_rollback(request, resources):
    backup = backup_directory(request.backup_dir)

    def execute(progress):
        try:
            return system.rollback_firmware(backup, progress)
        except system.UpgradeError as exc:
            raise UpdateFailed('rollback-failed', str(exc).strip() or 'Firmware rollback failed') from exc

    return execute


class FirmwareService(FirmwareServicer):
    def __init__(self, operations):
        self.operations = operations

    def GetCapabilities(self, request, context):
        package = default_package()
        targets = [pb.SYSTEM]
        if is_sm():
            targets.append(pb.EIO_CONTROLLER)
            if module.available():
                targets.append(pb.EIO_MODULE)
        return pb.Capabilities(targets=targets, default_package=package.name if package else '')

    def Inspect(self, request, context):
        try:
            with ExitStack() as resources:
                if request.rollback:
                    require(request.target == pb.SYSTEM and not request.images and not request.slot,
                            'Rollback inspection only supports the system backup')
                    system.inspect_system_rollback()
                    return pb.Inspection(target=pb.SYSTEM, rollback_available=True)
                paths = inputs(request, resources, inspecting=True)
                if request.target == pb.EIO_MODULE:
                    return pb.Inspection(target=request.target, slots=module.inspect(request.slot))
                path = paths.get(pb.COMPONENT_DEFAULT)
                if request.target == pb.EIO_CONTROLLER:
                    if path:
                        require(path.stat().st_size == controller.EIOFirmware.MAP3_FLASH_SIZE_1_MB,
                                'Expected a 1 MiB MAP3 image')
                        return pb.Inspection(target=request.target, firmware_name=Path(request.images[0].path).name)
                    info = controller.FirmwareUpdateChecker(strict=False).inspect()
                    return pb.Inspection(target=request.target, **{
                        key: info[key] for key in ('current_version', 'bundled_version',
                            'actual_sha256', 'integrity', 'update_needed', 'status',
                            'status_code', 'message') if info[key] is not None
                    })
                info = system.inspect_firmware(path)
                return pb.Inspection(target=pb.SYSTEM, firmware_name=info['firmware_name'],
                                     target_version=info['target_version'] or '',
                                     target_board=info['target_board'])
        except RequestError as exc:
            context.abort(exc.code, str(exc))
        except (UpdateFailed, system.UpgradeError) as exc:
            context.abort(grpc.StatusCode.FAILED_PRECONDITION, str(exc))

    def _submit(self, request, context, rollback=False):
        initial = pb.OperationStatus(operation_id=request.operation_id, rollback=rollback,
                                     target=pb.SYSTEM if rollback else request.target,
                                     slot=0 if rollback else request.slot)
        prepare = prepare_rollback if rollback else prepare_update
        try:
            yield from self.operations.stream(initial, lambda stack: prepare(request, stack), context)
        except RequestError as exc:
            context.abort(exc.code, str(exc))

    def Update(self, request, context):
        yield from self._submit(request, context)

    def Rollback(self, request, context):
        yield from self._submit(request, context, rollback=True)

    def GetStatus(self, request, context):
        try:
            return self.operations.get(request.operation_id)
        except RequestError as exc:
            context.abort(exc.code, str(exc))

    def ListOperations(self, request, context):
        return pb.History(operations=self.operations.history())
