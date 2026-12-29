# SPDX-License-Identifier: MIT
"""FWU v2 integration tests: real gRPC, private socket, no device access."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import hashlib
import importlib.util
import io
import json
import os
import sqlite3
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, call, patch
import uuid

import grpc

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'files'))
import fwu_client
import fwu_controller
import fwu_module
import fwu_service
import fwu_system
from fwu_client import FirmwareStub, pb
from fwu_operations import Operations
from gRPC.iot2050_firmware_pb2_grpc import add_FirmwareServicer_to_server


def key():
    return str(uuid.uuid4())


def load_helper(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    with patch.object(sys, 'path', [str(path.parent), *sys.path]):
        spec.loader.exec_module(module)
    return module


def load_cli():
    cli = {'__name__': 'cli'}
    path = HERE / 'files/iot2050-firmware-update.tmpl'
    exec(compile(path.read_text().replace('${PV}', '2.0.0'), str(path), 'exec'), cli)
    return cli


class MonitorTest(unittest.TestCase):
    def setUp(self):
        self.monitor = load_helper('monitor', HERE.parents[2] /
                                   'meta-sm/recipes-app/iot2050-eio-manager/files/iot2050_eio_fwu_monitor.py')

    def test_transient_failures_do_not_trigger_alerts(self):
        monitor = self.monitor
        with (patch.object(monitor, 'FirmwareStub') as stub,
              patch.object(monitor, 'channel'),
              patch.object(monitor, 'set_firmware_alert') as led,
              patch.object(monitor, 'broadcast_update_info') as wall,
              self.assertLogs(level='WARNING')):
            inspect = stub.return_value.Inspect
            unavailable = grpc.RpcError()
            unavailable.details = lambda: 'service starting'
            inspect.side_effect = [unavailable, pb.Inspection(status='runtime-unavailable'),
                                   pb.Inspection(status='up-to-date')]
            self.assertEqual(monitor.firmware_check(), 1)
            self.assertEqual(monitor.firmware_check(), 1)
            self.assertEqual(monitor.firmware_check(), 0)
            inspect.assert_called_with(pb.InspectRequest(target=pb.EIO_CONTROLLER),
                                       wait_for_ready=True, timeout=fwu_client.INSPECT_TIMEOUT)
            led.assert_not_called()
            wall.assert_not_called()

    def test_alert_refreshes_before_announcing_and_clears(self):
        monitor = self.monitor
        checks = [pb.Inspection(status='update-available', message='old'),
                  pb.Inspection(status='corrupt', message='current'),
                  pb.Inspection(status='up-to-date')]
        with (patch.object(monitor, 'inspect_controller', side_effect=checks),
              patch.object(monitor, 'list_logged_in_users', side_effect=[[], ['a'], ['a', 'b']]),
              patch.object(monitor.time, 'sleep'),
              patch.object(monitor, 'set_firmware_alert') as led,
              patch.object(monitor, 'broadcast_update_info') as wall):
            self.assertEqual(monitor.firmware_check(), 0)
            wall.assert_called_once_with('current')
            self.assertEqual(led.call_args_list, [call(True), call(False)])


class ControllerTest(unittest.TestCase):
    def test_release_null_programmer_after_success_and_failed_probe(self):
        lib = Mock()
        lib.flashrom_init.return_value = 0
        lib.flashrom_programmer_init.return_value = 0  # Leaves the handle NULL.
        lib.flashrom_flash_probe.side_effect = [0, 2]
        with patch.object(fwu_controller.ctypes, 'CDLL', return_value=lib):
            programmer = fwu_controller.FlashRomProgrammer(b'dummy', b'', None)
            programmer.release()
            lib.flashrom_programmer_shutdown.assert_called_once_with(programmer.flashprog)
            with self.assertRaises(fwu_controller.UpgradeError):
                fwu_controller.FlashRomProgrammer(b'dummy', b'', None)
        self.assertEqual(lib.flashrom_programmer_shutdown.call_count, 2)
        self.assertEqual(lib.flashrom_shutdown.call_count, 2)

    def test_map3_layout_and_size(self):
        from types import SimpleNamespace
        gpio = Mock()
        line = SimpleNamespace(Direction=Mock(), Value=Mock())
        size = 1024 * 1024
        image = b'A' * (784 * 1024) + b'B' * (208 * 1024) + b'C' * (32 * 1024)
        with (patch.dict(sys.modules, {'gpiod': gpio, 'gpiod.line': line}),
              patch.object(fwu_controller.EIOFirmware, 'find_line_by_name', return_value=('fake', 1)),
              patch.object(fwu_controller, 'FlashRomProgrammer') as programmer):
            for length in (784 * 1024, 816 * 1024, size - 1, size + 1):
                with self.subTest(length=length), self.assertRaises(fwu_controller.UpgradeError):
                    fwu_controller.EIOFirmware(bytes(length))
            gpio.request_lines.assert_not_called()

            def read(buffer, length):
                buffer.raw = b'R' * length

            programmer.return_value.read.side_effect = read
            controller = fwu_controller.EIOFirmware(image)
            try:
                controller.write()
                expected = b'A' * (784 * 1024) + b'R' * (208 * 1024) + b'C' * (32 * 1024)
                programmer.return_value.write.assert_called_once_with(expected, size)
            finally:
                controller.close()
            gpio.request_lines.return_value.release.assert_called_once()


class ServiceTest(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        enter = self.stack.enter_context
        self.root = Path(enter(tempfile.TemporaryDirectory()))
        self.source = self.root / 'image.bin'
        self.source.write_bytes(b'original')
        self.image = pb.FirmwareImage(path=str(self.source))
        self.ops = Operations(self.root)
        self.stack.callback(self.ops.close)
        self.service = fwu_service.FirmwareService(self.ops)
        self.sm = enter(patch.object(fwu_service, 'is_sm', return_value=True))
        self.slot = self.root / 'slot1'
        self.slot.mkdir()
        (self.slot / 'article_number').write_text('6ES7 647-0CM00-1AA2\n')
        (self.slot / 'status').write_text('Configured: Yes\n')
        enter(patch.object(fwu_module, 'CONTROLLER', self.root))
        enter(patch.object(fwu_service, 'FW_DIR', self.root))
        self.system = enter(patch.object(fwu_system, 'update_firmware', return_value={'reboot_required': True}))
        self.controller_original = fwu_controller.update
        self.controller = enter(patch.object(fwu_controller, 'update', return_value={'reboot_required': True}))
        self.rollback = enter(patch.object(fwu_system, 'rollback_firmware', return_value={'reboot_required': True}))
        socket = str(self.root / 'test.sock')
        enter(patch.object(fwu_client, 'SOCKET', socket))
        self.server = grpc.server(enter(ThreadPoolExecutor(6)))
        add_FirmwareServicer_to_server(self.service, self.server)
        self.assertTrue(self.server.add_insecure_port('unix://' + socket))
        self.server.start()
        self.stack.callback(lambda: self.server.stop(0).wait())
        self.stub = FirmwareStub(enter(fwu_client.channel()))

    def update(self, target=pb.SYSTEM, **options):
        options.setdefault('operation_id', key())
        options.setdefault('images', [self.image])
        return self.stub.Update(pb.UpdateRequest(target=target, **options), timeout=5)

    def rejected(self, stream, code):
        with self.assertRaises(grpc.RpcError) as ctx:
            list(stream)
        self.assertEqual(ctx.exception.code(), code)

    def test_disconnect_during_snapshot_keeps_uuid_visible(self):
        copying = threading.Event()
        release = threading.Event()
        snapshot = fwu_service.snapshot
        request = pb.StatusRequest(operation_id=key())

        def slow_copy(*args):
            copying.set()
            self.assertTrue(release.wait(5))
            return snapshot(*args)

        with patch.object(fwu_service, 'snapshot', slow_copy):
            stream = self.update(operation_id=request.operation_id)
            try:
                self.assertTrue(copying.wait(3))
                self.assertTrue(stream.cancel())
                pending = self.stub.GetStatus(request, timeout=2)
                self.assertEqual((pending.state, pending.stage), (pb.RUNNING, 'preparing-inputs'))
                self.assertFalse(self.ops.history())
                self.system.assert_not_called()
                self.rejected(self.update(), grpc.StatusCode.RESOURCE_EXHAUSTED)
            finally:
                release.set()
        self.assertTrue(self.ops._writer.acquire(timeout=3))
        self.ops._writer.release()
        final = self.stub.GetStatus(request, timeout=2)
        self.assertEqual(final.state, pb.SUCCEEDED)
        self.assertEqual(final.started_at, pending.started_at)
        self.system.assert_called_once()

    def test_snapshot_rejection_does_not_reserve_uuid(self):
        operation = key()
        self.rejected(self.update(operation_id=operation, images=[]), grpc.StatusCode.NOT_FOUND)
        with self.assertRaises(grpc.RpcError) as ctx:
            self.stub.GetStatus(pb.StatusRequest(operation_id=operation))
        self.assertEqual(ctx.exception.code(), grpc.StatusCode.NOT_FOUND)
        final = list(self.update(operation_id=operation))[-1]
        self.assertEqual(final.state, pb.SUCCEEDED)
        with patch.object(fwu_service, 'snapshot') as copy:
            self.rejected(self.update(operation_id=operation), grpc.StatusCode.ALREADY_EXISTS)
            copy.assert_not_called()
        self.assertEqual(self.ops.get(operation), final)

    def test_disconnect_does_not_release_writer_or_inputs(self):
        release = threading.Event()
        self.stack.callback(release.set)

        def write(path, backup_dir, names, reset, progress, **kwargs):
            progress('writing')
            self.assertTrue(release.wait(5))
            self.assertEqual(path.read_bytes(), b'original')
            for i in range(100):
                progress(f'writing-{i}')
            return {'reboot_required': True}

        self.system.side_effect = write
        stream = self.update()
        initial = next(stream)
        self.assertEqual(initial.state, pb.RUNNING)
        self.assertEqual(next(stream).stage, 'writing')
        stream.cancel()
        self.source.write_bytes(b'changed')
        status = pb.StatusRequest(operation_id=initial.operation_id)
        self.assertEqual(self.stub.GetStatus(status).stage, 'writing')
        busy = grpc.StatusCode.RESOURCE_EXHAUSTED
        self.rejected(self.update(pb.EIO_CONTROLLER), busy)
        self.rejected(self.update(pb.EIO_MODULE, slot=1, images=[
            pb.FirmwareImage(path=str(self.source), component=pb.CHIP_A)]), busy)
        self.rejected(self.stub.Rollback(pb.RollbackRequest(operation_id=key())), busy)
        release.set()
        self.ops._pool.submit(lambda: None).result(timeout=5)
        self.assertFalse(self.system.call_args.args[0].exists())
        self.assertEqual(self.stub.GetStatus(status).state, pb.SUCCEEDED)
        self.assertEqual(list(self.update(pb.EIO_CONTROLLER))[-1].state, pb.SUCCEEDED)
        self.assertEqual(self.stub.GetStatus(status).target, pb.SYSTEM)
        self.rejected(self.update(operation_id=initial.operation_id), grpc.StatusCode.ALREADY_EXISTS)
        self.system.assert_called_once()

    def test_invalid_combinations_never_reach_hardware(self):
        invalid = grpc.StatusCode.INVALID_ARGUMENT
        self.rejected(self.update(pb.TARGET_UNSPECIFIED), invalid)
        self.rejected(self.update(slot=1), invalid)
        self.rejected(self.update(images=[self.image, self.image]), invalid)
        self.rejected(self.update(pb.EIO_MODULE, slot=1), invalid)
        self.rejected(self.update(pb.EIO_MODULE, slot=7), invalid)
        self.rejected(self.update(pb.EIO_CONTROLLER, system_options=pb.SystemOptions()), invalid)
        self.rejected(self.update(system_options=pb.SystemOptions(reset=True, preserve_list=['x'])), invalid)
        self.rejected(self.update(images=[], system_options=pb.SystemOptions(force=True)), invalid)
        self.rejected(self.update(operation_id='bad'), invalid)
        self.rejected(self.update(images=[]), grpc.StatusCode.NOT_FOUND)
        self.sm.return_value = False
        self.assertEqual(list(self.stub.GetCapabilities(pb.Empty()).targets), [pb.SYSTEM])
        self.rejected(self.update(pb.EIO_CONTROLLER), grpc.StatusCode.FAILED_PRECONDITION)
        self.assertFalse(self.stub.ListOperations(pb.Empty()).operations)
        self.assertEqual(list(self.update())[-1].state, pb.SUCCEEDED)
        self.system.assert_called_once()
        self.controller.assert_not_called()

    def test_missing_firmware_rejected_before_admission(self):
        missing = str(self.root / 'missing.bin')
        with patch.object(fwu_controller, 'EIO_FWU_MAP3_FW_BIN', missing):
            for target in (pb.SYSTEM, pb.EIO_CONTROLLER):
                self.rejected(self.update(target, images=[]), grpc.StatusCode.NOT_FOUND)
                self.rejected(self.update(target, images=[pb.FirmwareImage(path=missing)]),
                              grpc.StatusCode.NOT_FOUND)
        self.assertFalse(self.ops.history())

    def test_module_order_and_partial_result(self):
        a = pb.FirmwareImage(path=str(self.source), component=pb.CHIP_A)
        b = pb.FirmwareImage(path=str(self.source), component=pb.CHIP_B)
        self.assertEqual(list(self.update(pb.EIO_MODULE, slot=1, images=[b]))[-1].state, pb.SUCCEEDED)
        self.assertFalse((self.slot / 'fwa').exists())
        (self.slot / 'fwb').unlink()
        (self.slot / 'fwb').mkdir()
        with self.assertLogs(level='ERROR'):
            result = list(self.update(pb.EIO_MODULE, slot=1, images=[b, a]))[-1]
        self.assertEqual((self.slot / 'fwa').read_bytes(), b'original')
        self.assertEqual(result.state, pb.FAILED)
        self.assertEqual([(c.component, c.state) for c in result.components],
                         [(pb.CHIP_A, pb.SUCCEEDED), (pb.CHIP_B, pb.FAILED)])
        self.assertEqual(self.stub.GetStatus(pb.StatusRequest()), result)

    def test_eiofs_on_demand(self):
        root = self.root / 'controller'
        with (patch.object(fwu_module, 'CONTROLLER', root),
              patch.object(fwu_module, 'DAEMON', sys.executable),
              patch.object(fwu_module.subprocess, 'run') as start):
            start.side_effect = lambda *args, **kwargs: root.mkdir()
            self.assertIn(pb.EIO_MODULE, self.stub.GetCapabilities(pb.Empty()).targets)
            start.assert_not_called()
            self.stub.Inspect(pb.InspectRequest(target=pb.EIO_MODULE))
            self.stub.Inspect(pb.InspectRequest(target=pb.EIO_MODULE))
            start.assert_called_once_with(['systemctl', 'start', 'iot2050-eiofsd.service'],
                                          check=True, timeout=15)

    def test_unavailable_eiofs_does_not_block_system(self):
        with (patch.object(fwu_module, 'CONTROLLER', self.root / 'missing'),
              patch.object(fwu_module, 'DAEMON', str(self.root / 'missing'))):
            self.assertEqual(list(self.stub.GetCapabilities(pb.Empty()).targets),
                             [pb.SYSTEM, pb.EIO_CONTROLLER])
            chip = pb.FirmwareImage(component=pb.CHIP_A, path=str(self.source))
            self.rejected(self.update(pb.EIO_MODULE, slot=1, images=[chip]),
                          grpc.StatusCode.FAILED_PRECONDITION)
            self.assertEqual(list(self.update())[-1].state, pb.SUCCEEDED)

    def test_controller_readback_and_cleanup(self):
        # Exercise the real backend through RPC, replacing only the hardware.
        with (patch.object(fwu_controller, 'update', self.controller_original),
              patch.object(fwu_controller, 'EIOFirmware') as device):
            device.return_value.write_firmware = b'expected'
            device.return_value.read.return_value.raw = b'wrong'
            with self.assertLogs(level='ERROR'):
                result = list(self.update(pb.EIO_CONTROLLER))[-1]
            self.assertEqual(result.state, pb.FAILED)
            device.return_value.close.assert_called_once()
            device.return_value.read.return_value.raw = b'expected'
            self.assertEqual(list(self.update(pb.EIO_CONTROLLER))[-1].state, pb.SUCCEEDED)
            self.assertEqual(device.return_value.close.call_count, 2)

    def test_bundled_map3_recovery_without_runtime_version(self):
        image = self.root / 'map3-fw.bin'
        metadata = self.root / 'firmware-version'
        version = self.root / 'version'
        data = bytes(fwu_controller.EIOFirmware.MAP3_FLASH_SIZE_1_MB)
        image.write_bytes(data)
        metadata.write_text(json.dumps({'version': 'V1', 'sha1sum': hashlib.sha1(data).hexdigest()}))
        with (patch.object(fwu_controller, 'update', self.controller_original),
              patch.object(fwu_controller, 'EIO_FWU_MAP3_FW_BIN', image),
              patch.object(fwu_controller, 'EIO_FWU_META', metadata),
              patch.object(fwu_controller, 'EIO_FS_FW_VER', version),
              patch.object(fwu_controller, 'EIOFirmware') as device):
            device.return_value.write_firmware = data
            device.return_value.read.return_value.raw = data
            inspection = self.stub.Inspect(pb.InspectRequest(target=pb.EIO_CONTROLLER))
            self.assertEqual(inspection.status, 'runtime-unavailable')
            recovered = list(self.update(pb.EIO_CONTROLLER, images=[]))[-1]
            self.assertEqual(recovered.state, pb.SUCCEEDED)
            self.assertTrue(recovered.reboot_required)
            device.return_value.write.assert_called_once()

            version.write_text('V1\n')
            skipped = list(self.update(pb.EIO_CONTROLLER, images=[]))[-1]
            self.assertEqual(skipped.state, pb.SUCCEEDED)
            self.assertFalse(skipped.reboot_required)

            version.unlink()
            image.write_bytes(b'X' + data[1:])
            with self.assertLogs(level='ERROR'):
                corrupt = list(self.update(pb.EIO_CONTROLLER, images=[]))[-1]
            self.assertEqual(corrupt.state, pb.FAILED)
            self.assertIn('integrity check', corrupt.message)
            device.assert_called_once_with(data)

    def test_system_options_and_error_codes(self):
        options = pb.SystemOptions(preserve_list=['boot_targets'], no_backup=True, no_verify=True)
        self.system.side_effect = fwu_system.UpgradeError('test', fwu_system.ErrorCode.BAD_SIGNATURE.value)
        with self.assertLogs(level='ERROR'):
            result = list(self.update(system_options=options))[-1]
        self.assertEqual(result.code, 'bad-signature')
        self.assertEqual(result.message, 'test')
        self.assertEqual(self.system.call_args.args[2], ['boot_targets'])
        self.assertEqual(self.system.call_args.kwargs, {'backup': False, 'verify_package': False})

    def test_force_update_uses_same_writer_and_checks_size(self):
        options = pb.SystemOptions(force=True)
        with patch.object(fwu_system, 'ForceUpdate') as raw:
            with self.assertLogs(level='ERROR'):
                failed = list(self.update(system_options=options))[-1]
            self.assertEqual(failed.code, 'firmware-incompatible')
            self.assertEqual(failed.message, 'Unexpected raw OSPI image size')
            raw.assert_not_called()
            with self.source.open('wb') as file:
                file.truncate(fwu_system.BootloaderFirmware.IMAGE_SIZE)
            result = list(self.update(system_options=options))[-1]
            self.assertEqual(result.state, pb.SUCCEEDED)
            raw.return_value.update.assert_called_once()
        self.system.assert_not_called()

    def test_cli_flash_io_failures_warn_against_reboot(self):
        cli = load_cli()
        size = fwu_system.pkg.IMAGE_SIZE
        with self.source.open('wb') as image:
            image.truncate(size)
        device = self.root / 'mtd0'
        device.write_bytes(b'X' * 65536)
        for stage, message in [('erase', 'Flash erasing failed'), ('write', 'write failed'),
                               ('readback', 'readback failed')]:
            errors = io.StringIO()
            with (self.subTest(stage=stage), self.assertLogs(level='ERROR'),
                  redirect_stdout(io.StringIO()), redirect_stderr(errors),
                  patch.object(fwu_system, 'FlashWriteProtectGuard'),
                  patch.object(fwu_system.MtdDevice, 'get_mtd_info',
                               return_value=(device, size, 65536, 'boot')),
                  patch.object(fwu_system.fcntl, 'ioctl') as erase, ExitStack() as stack):
                if stage == 'erase':
                    erase.side_effect = OSError('erase failed')
                elif stage == 'write':
                    stack.enter_context(patch.object(fwu_system.MtdDevice, 'write',
                                                     side_effect=fwu_system.UpgradeError(message)))
                else:
                    stack.enter_context(patch.object(fwu_system.MtdDevice, 'write', return_value=0))
                    stack.enter_context(patch.object(fwu_system.MtdDevice, 'read',
                                                     side_effect=OSError(message)))
                rc = cli['main'](['iot2050-firmware-update', '-q', '-f', str(self.source)])
                self.assertEqual(rc, 5)
                self.assertIn('do not reboot', errors.getvalue())
                status = self.ops.get('')
                self.assertEqual(status.code, 'flashing-failed')
                self.assertIn(message, status.message)

    def test_rollback_reports_specific_failure(self):
        message = 'Rollback backup integrity check failed'
        self.rollback.side_effect = fwu_system.UpgradeError(message)
        with self.assertLogs(level='ERROR'):
            final = list(self.stub.Rollback(pb.RollbackRequest(operation_id=key())))[-1]
        self.assertEqual((final.code, final.message), ('rollback-failed', message))
        self.assertEqual(self.stub.GetStatus(pb.StatusRequest()), final)

    def test_cockpit_module_inspection(self):
        inspection = self.stub.Inspect(pb.InspectRequest(target=pb.EIO_MODULE))
        self.assertEqual(len(inspection.slots), 1)
        self.assertTrue(inspection.slots[0].available)
        (self.slot / 'status').write_text('Configured: No\n')
        inspection = self.stub.Inspect(pb.InspectRequest(target=pb.EIO_MODULE, slot=1))
        self.assertFalse(inspection.slots[0].available)

    def test_cli_compatibility(self):
        cli = load_cli()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli['main'](['iot2050-firmware-update', '-q', '-r', str(self.source)]), 0)
            self.assertTrue(self.system.call_args.args[3])
            self.assertEqual(cli['main'](['iot2050-firmware-update', '-q', '-b']), 1)
            self.assertEqual(cli['main'](['iot2050-fwu', 'system', 'rollback', '-q']), 0)
            self.assertEqual(cli['main'](['iot2050-module-firmware-update', '-s', '1', '-fwb', str(self.source)]), 0)
            self.assertEqual(cli['main'](['iot2050-fwu', 'controller', 'update', str(self.source)]), 0)
            self.assertEqual(cli['main'](['iot2050-fwu', 'status']), 0)
            self.assertEqual(cli['main'](['iot2050-fwu', 'history']), 0)
        self.assertEqual((self.slot / 'fwb').read_bytes(), b'original')
        self.assertEqual(self.rollback.call_count, 2)
        self.controller.assert_called_once()

    def test_cli_rollback_rejects_update_arguments(self):
        cli = load_cli()
        for arg in ('-n', '--no-verify', str(self.source)):
            with (self.subTest(arg=arg), redirect_stderr(io.StringIO()),
                  self.assertRaises(SystemExit) as error):
                cli['main'](['iot2050-firmware-update', '-b', '-q', arg])
            self.assertEqual(error.exception.code, 2)
        self.rollback.assert_not_called()

    def test_cli_inspect_allows_time_for_eiofs(self):
        cli = load_cli()
        stub = Mock()
        args = cli['parse'](['iot2050-fwu', 'module', 'inspect'])
        with redirect_stdout(io.StringIO()):
            cli['run'](stub, args)
        self.assertGreater(stub.Inspect.call_args.kwargs['timeout'], 25)

    def test_cockpit_uses_service_history(self):
        web = HERE.parents[2] / 'meta-example/recipes-webui/iot2050-cockpit-firmware/files'
        center = load_helper('center', web / 'firmware-center.py')
        store = center.StagingStore(self.root / 'uploads')
        token = store.import_file(self.source)['token']
        args = center.argparse.Namespace(action='start', subject='system', id=key(),
                                         payload='{"token":"%s"}' % token)
        accepted = center.dispatch(self.stub, store, args)
        self.assertEqual(accepted['id'], args.id)
        self.assertEqual(store.list(), [])
        self.ops._pool.submit(lambda: None).result(timeout=5)
        args.action, args.subject = 'task', args.id
        self.assertEqual(center.dispatch(self.stub, store, args)['state'], 'succeeded')

    def test_cockpit_staging_gc_only_collects_expired_orphans(self):
        web = HERE.parents[2] / 'meta-example/recipes-webui/iot2050-cockpit-firmware/files'
        center = load_helper('center', web / 'firmware-center.py')
        store = center.StagingStore(self.root / 'uploads')
        active = store.import_file(self.source)['token']
        recent, expired = key(), key()
        (store.staging_dir / recent).touch()
        for name in (expired, expired + '.json.tmp', 'other', active):
            path = store.staging_dir / name
            path.touch()
            os.utime(path, (0, 0))
        self.assertEqual(store.gc(), [expired])
        self.assertEqual({p.name for p in store.staging_dir.iterdir()},
                         {recent, 'other', active, active + '.json'})

    def test_history_and_interrupted_recovery(self):
        ids = [key() for _ in range(11)]
        for value in ids:
            self.ops._admit(pb.OperationStatus(operation_id=value, target=pb.SYSTEM, state=pb.RUNNING))
        self.assertEqual(len(self.stub.ListOperations(pb.Empty()).operations), 10)
        self.rejected(self.update(operation_id=ids[0]), grpc.StatusCode.ALREADY_EXISTS)
        self.system.assert_not_called()
        with self.assertRaises(grpc.RpcError) as ctx:
            self.stub.GetStatus(pb.StatusRequest(operation_id=ids[0]))
        self.assertEqual(ctx.exception.code(), grpc.StatusCode.NOT_FOUND)
        reopened = Operations(self.root)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.get('').operation_id, ids[-1])
        self.assertEqual(reopened.get(ids[-1]).state, pb.INTERRUPTED)

    def test_retry_unsaved_result_before_accepting_another_write(self):
        # The admission record exists but SQLite cannot write the terminal state.
        with patch.object(self.ops, '_finish', side_effect=sqlite3.OperationalError('disk full')):
            with self.assertLogs(level='ERROR'):
                final = list(self.update())[-1]
            request = pb.StatusRequest(operation_id=final.operation_id)
            self.assertEqual(final.state, pb.SUCCEEDED)
            self.assertEqual(self.stub.GetStatus(request), final)
            self.rejected(self.update(pb.EIO_CONTROLLER), grpc.StatusCode.UNAVAILABLE)
            self.assertEqual(self.stub.GetStatus(request), final)
            self.controller.assert_not_called()
        self.assertEqual(list(self.update(pb.EIO_CONTROLLER))[-1].state, pb.SUCCEEDED)
        self.system.assert_called_once()
        saved = self.stub.GetStatus(request)
        self.assertEqual(saved.state, pb.SUCCEEDED)
        self.assertNotIn('could not save', saved.message)
        reopened = Operations(self.root)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.get(final.operation_id), saved)


if __name__ == '__main__':
    unittest.main()
