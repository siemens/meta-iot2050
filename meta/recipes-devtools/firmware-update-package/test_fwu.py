# SPDX-License-Identifier: MIT
"""Exercise the generator and updater together without accessing flash."""

import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from contextlib import contextmanager
from unittest.mock import Mock, patch

from cryptography import x509
from cryptography.hazmat.primitives import serialization

HERE = Path(__file__).resolve().parent
FILES = HERE / 'files'
RUNTIME = HERE.parents[1] / 'recipes-app/iot2050-firmware-update/files'


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


with patch.object(sys, 'path', [str(RUNTIME), *sys.path]):
    import fwu_package as pkg
    generator = load(FILES / 'iot2050-generate-fwu-tarball.py')
    service = load(RUNTIME / 'fwu_system.py')


class FirmwareTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.inputs = self.root / 'firmware'
        self.inputs.mkdir()
        self.template = self.root / 'update.conf.json.tmpl'
        self.manifest = json.loads((FILES / self.template.name).read_text())
        self.pg1, self.pg2 = self.manifest['firmware']
        for entry in self.manifest['firmware']:
            with (self.inputs / entry['name']).open('wb') as output:
                output.truncate(0x8c0000)
        (self.inputs / 'u-boot-initial-env').write_text('model=standard\n')

    def generate(self):
        self.template.write_text(json.dumps(self.manifest))
        generator.generate(self.root, 'V02.00.19', '', '', '', 'dummy', FILES / 'custMpk.pem')

    def demo_public_key(self):
        # Use the same certificate as the updater's Debian recipe.
        cert = x509.load_pem_x509_certificate(Path(service.__file__).with_name('custMpk.crt').read_bytes())
        pub = self.root / 'public.key'
        pub.write_bytes(cert.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
        return pub

    def select(self, board):
        archive = next(self.root.glob('*.tar.xz')).open('rb')
        self.addCleanup(archive.close)
        with patch.object(service, 'BoardInfo') as info:
            info.return_value.board_name = board
            info.return_value.os_info = {'BUILD_ID': 'V02.00.19'}
            package = service.FirmwareTarball(archive, None, None, True)
        self.addCleanup(package.close)
        return package

    def test_package_boundaries(self):
        pkg.check_limits(128, 64 * 1024 * 1024)
        with self.assertRaises(ValueError):
            pkg.check_limits(129, 0)
        with self.assertRaises(ValueError):
            pkg.check_limits(1, 64 * 1024 * 1024 + 1)

    def test_oversized_package_rejected_before_signing(self):
        for index in range(6):
            name = f'extra{index}.bin'
            self.manifest['firmware'].append(dict(self.pg2, name=name, target_boards=[f'board{index}']))
            with (self.inputs / name).open('wb') as image:
                image.truncate(pkg.IMAGE_SIZE)
        with patch.object(generator, 'sign_firmware') as sign:
            with self.assertRaisesRegex(ValueError, 'extracted size'):
                self.generate()
            sign.assert_not_called()
        self.assertFalse(list(self.root.glob('*.tar.xz')))

    def test_signed_package_limits(self):
        self.generate()
        output = next(self.root.glob('*.tar.xz'))
        with tarfile.open(output) as archive:
            members = archive.getmembers()
        # Two images share one environment, plus the manifest and one signature.
        self.assertEqual(len(members), 5)
        size = sum(member.size for member in members)
        output.unlink()

        with patch.object(pkg, 'MAX_MEMBERS', len(members) - 1):
            with self.assertRaisesRegex(ValueError, 'member count'):
                self.generate()
            self.assertFalse(output.exists())
        with patch.object(pkg, 'MAX_EXTRACTED_SIZE', size - 1):
            with self.assertRaisesRegex(ValueError, 'extracted size'):
                self.generate()
            self.assertFalse(output.exists())
        with (patch.object(pkg, 'MAX_MEMBERS', len(members)),
              patch.object(pkg, 'MAX_EXTRACTED_SIZE', size)):
            self.generate()
        self.assertTrue(output.is_file())

    def reset_updater(self, package, progress=None):
        interactor = service.NonInteractiveInterface(progress)
        with (patch.object(service, 'MtdDevice') as mtd,
              patch.object(service.subprocess, 'run', return_value=Mock(stdout=bytes(0x20000)))):
            mtd.return_value.get_mtd_info.side_effect = lambda i: (
                'mock', 0x20000, 0x10000, ('env', 'env.backup')[i])
            updater = service.FirmwareUpdate(package, self.root, interactor,
                                             reset=True, verify_package=True)
        self.addCleanup(updater.close)
        return updater

    def check_signature_progress(self, package, expected):
        events = []
        updater = self.reset_updater(package, lambda stage, msg: events.append(stage))
        for kind in ('uboot', 'env'):
            updater.firmwares[kind].get_flash_write_targets = Mock(return_value=[])
        with patch.object(service, 'FlashWriteProtectGuard'), patch.object(service, 'flash_and_verify'):
            updater.update()
        self.assertEqual([event for event in events if event.startswith('signature-')], [expected])

    def test_default(self):
        self.generate()
        package = self.select('SIMATIC IOT2050 Basic PG2')
        self.assertEqual(package.inspect()['target_version'], 'V02.00.19')
        self.assertEqual(package.get_file_name('env'), 'u-boot-initial-env')
        self.assertFalse(hasattr(package._jsonobj.firmware[1], 'clear_otp_block'))
        with package.get_file(self.pg2['name']) as image:
            image.seek(0x6c0000 - 1)
            self.assertEqual(image.read(65538), b'\0' + b'\xff' * 65536 + b'\0')
        self.assertEqual((self.inputs / self.pg2['name']).read_bytes()[0x6c0000], 0)
        package.PUBLIC_KEY_PATH = self.demo_public_key()
        # PG1 image only targets unsigned boards, while PG2 targets PG2 Advanced too.
        self.assertFalse(Path(package.get_file_path(self.pg1['name'] + '.sig')).exists())
        self.assertTrue(Path(package.get_file_path(self.pg2['name'] + '.sig')).exists())
        self.assertTrue(package.verify_firmware_signature(self.pg2['name']))
        self.check_signature_progress(package, 'signature-verified')
        pg1_pkg = self.select('SIMATIC IOT2050 Basic')
        pg1_pkg.PUBLIC_KEY_PATH = package.PUBLIC_KEY_PATH
        self.assertFalse(pg1_pkg.verify_firmware_signature(self.pg1['name']))
        self.check_signature_progress(pg1_pkg, 'signature-skipped')

    def test_unsigned_policy(self):
        self.manifest['firmware'] = [
            self.pg1,
            dict(self.pg2, name='pg2-basic.bin', target_boards=['SIMATIC IOT2050 Basic PG2']),
            dict(self.pg2, name='pg2-secure.bin', target_boards=['SIMATIC IOT2050 Advanced PG2']),
        ]
        shutil.copy(self.inputs / self.pg2['name'], self.inputs / 'pg2-basic.bin')
        shutil.copy(self.inputs / self.pg2['name'], self.inputs / 'pg2-secure.bin')
        self.generate()

        pub = self.demo_public_key()

        # PG1 and PG2 Basic images have no .sig and are accepted on those boards.
        for board, name in (
            ('SIMATIC IOT2050 Advanced', self.pg1['name']),
            ('SIMATIC IOT2050 Basic PG2', 'pg2-basic.bin'),
        ):
            pkg = self.select(board)
            pkg.PUBLIC_KEY_PATH = pub
            self.assertFalse(Path(pkg.get_file_path(name + '.sig')).exists())
            pkg.verify_firmware_signature(name)
            # If a bogus .sig is present, verification still fails.
            Path(pkg.get_file_path(name + '.sig')).write_bytes(b'bad')
            with self.assertRaises(service.UpgradeError) as ctx:
                pkg.verify_firmware_signature(name)
            self.assertEqual(ctx.exception.code, service.ErrorCode.BAD_SIGNATURE.value)
            # If a .sig is present but the public key is missing, verification fails.
            pkg.PUBLIC_KEY_PATH = self.root / 'missing-public.key'
            with self.assertRaises(service.UpgradeError) as ctx:
                pkg.verify_firmware_signature(name)
            self.assertEqual(ctx.exception.code, service.ErrorCode.MISSING_PUBLIC_KEY.value)

        # PG2 Advanced requires a valid .sig and fails closed when missing.
        adv = self.select('SIMATIC IOT2050 Advanced PG2')
        adv.PUBLIC_KEY_PATH = pub
        self.assertTrue(Path(adv.get_file_path('pg2-secure.bin.sig')).exists())
        adv.verify_firmware_signature('pg2-secure.bin')
        Path(adv.get_file_path('pg2-secure.bin.sig')).unlink()
        with self.assertRaises(service.UpgradeError) as ctx:
            adv.verify_firmware_signature('pg2-secure.bin')
        self.assertEqual(ctx.exception.code, service.ErrorCode.MISSING_SIGNATURE.value)
        self.assertIn('pg2-secure.bin.sig', str(ctx.exception))
        self.assertNotIn(adv.extract_path, str(ctx.exception))

    def test_extra_image(self):
        extra = dict(self.pg2, name='extra.bin', environment='extra.env', target_boards=['extra'])
        self.manifest['firmware'].append(extra)
        shutil.copy(self.inputs / self.pg2['name'], self.inputs / 'extra.bin')
        (self.inputs / 'extra.env').write_text('model=extra\n')
        self.generate()
        package = self.select('extra')
        self.assertEqual(package.inspect()['firmware_name'], 'extra.bin')
        self.assertEqual(package.get_file_name('env'), 'extra.env')
        self.assertEqual(Path(package.generate_env_firmware([])).read_bytes(), b'model=extra\n')
        package._jsonobj.firmware[2].environment = '../outside'
        with self.assertRaises(service.UpgradeError):
            package.inspect()

    def test_preserve_multiple_env_variables(self):
        self.pg1['environment'] = 'custom.env'
        defaults = 'boot_targets=usb0\nwatchdog_timeout_ms=10\nbootdelay=4\n'
        (self.inputs / 'custom.env').write_text(defaults)
        self.generate()
        package = self.select('SIMATIC IOT2050 Basic')
        preserved = ['boot_targets=mmc0', 'watchdog_timeout_ms=99']
        for entries in (preserved, preserved[::-1]):
            with self.subTest(entries=entries):
                merged = Path(package.generate_env_firmware(entries))
                self.assertEqual(merged.read_text().splitlines(), ['bootdelay=4', *entries])
        self.assertEqual(Path(package.get_file_path('custom.env')).read_text(), defaults)

    def test_preserve_env_duplicates_and_missing_final_newline(self):
        (self.inputs / 'u-boot-initial-env').write_text(
            'mode=old\n# keep\nmode=other\nmode_extra=unchanged')
        self.generate()
        package = self.select('SIMATIC IOT2050 Basic')
        merged = Path(package.generate_env_firmware(['mode=new', 'args=a=b', 'mode=new']))
        self.assertEqual(merged.read_text(), '# keep\nmode_extra=unchanged\nmode=new\nargs=a=b\n')

    def test_invalid_inputs(self):
        for change in (dict(name='../image'), dict(name='missing.bin'),
                       dict(target_boards=self.pg1['target_boards']),
                       dict(environment=self.pg1['name'])):
            with self.subTest(change), self.assertRaises(ValueError):
                self.manifest['firmware'][1] = dict(self.pg2, **change)
                self.generate()

    def test_invalid_image_sizes(self):
        self.generate()
        for entry in (self.pg1, self.pg2):
            package = self.select(entry['target_boards'][0])
            source = self.inputs / entry['name']
            extracted = Path(package.get_file_path(entry['name']))
            for size in (0x800000, 0x8c0001):
                with self.subTest(image=entry['name'], size=size):
                    for path in (source, extracted):
                        with path.open('r+b') as image:
                            image.truncate(size)
                    with self.assertRaisesRegex(ValueError, 'Unexpected size'):
                        self.generate()
                    with self.assertRaises(service.UpgradeError) as ctx:
                        package.inspect()
                    self.assertEqual(ctx.exception.code, service.ErrorCode.INVALID_FIRMWARE.value)
            with source.open('wb') as image:
                image.truncate(0x8c0000)

    def test_missing_environment(self):
        self.generate()
        package = self.select('SIMATIC IOT2050 Basic')
        Path(package.get_file_path('u-boot-initial-env')).unlink()
        for name in (None, 'missing.env'):
            with self.subTest(environment=name):
                if name:
                    package._jsonobj.firmware[0].environment = name
                with self.assertRaises(service.UpgradeError) as ctx:
                    package.inspect()
                self.assertEqual(ctx.exception.code, service.ErrorCode.INVALID_FIRMWARE.value)

    def test_rollback_uses_fixed_environment_name(self):
        template = Path(service.__file__).with_name('update.conf.json.tmpl')
        backup_image = json.loads(template.read_text())['firmware'][0]['name']
        self.pg1['environment'] = backup_image
        (self.inputs / backup_image).write_text('model=custom\n')
        self.generate()
        board = 'SIMATIC IOT2050 Basic'
        package = self.select(board)
        updater = self.reset_updater(package)

        def open_fixture(path, *args, **kwargs):
            if path == '/usr/share/iot2050/fwu/update.conf.json':
                return template.open(*args, **kwargs)
            if path == '/sys/firmware/devicetree/base/model':
                return io.StringIO(board)
            return open(path, *args, **kwargs)

        with patch.object(service, 'open', open_fixture, create=True):
            updater.firmwares['uboot'].read = Mock(return_value=bytes(0x8c0000))
            updater.backup()
        with tarfile.open(updater.rollback_fw_tar) as backup:
            self.assertEqual(backup.getnames(), [backup_image, 'u-boot-initial-env', 'update.conf.json'])
            with backup.extractfile('u-boot-initial-env') as env:
                self.assertEqual(env.read(), b'model=custom\n')
        with patch.object(service, 'BoardInfo') as info:
            info.return_value.board_name = board
            rollback = service.FirmwareUpdate(None, self.root, updater.interactor, rollback=True)
            self.addCleanup(rollback.tarball.close)
            self.addCleanup(rollback.close)
            self.assertNotIn('env', rollback.firmwares)

    def test_unsafe_member_names(self):
        self.generate()
        package = self.select('SIMATIC IOT2050 Basic')
        sig_name = self.pg1['name'] + '.sig'
        sig_path = Path(package.get_file_path(sig_name))
        sig_path.write_bytes(b'sig')
        package.extracted_files.append(str(sig_path))
        for bad_env in (
            '-flag.env', 'bad;id.env', 'bad env.txt', '../outside',
            'update.conf.json', self.pg1['name'], sig_name,
        ):
            with self.subTest(environment=bad_env):
                if '/' not in bad_env:
                    env_path = Path(package.get_file_path(bad_env))
                    if not env_path.exists():
                        env_path.write_text('model=bad\n')
                    if str(env_path) not in package.extracted_files:
                        package.extracted_files.append(str(env_path))
                package._jsonobj.firmware[0].environment = bad_env
                with self.assertRaises(service.UpgradeError) as ctx:
                    package.inspect()
                self.assertEqual(ctx.exception.code, service.ErrorCode.INVALID_FIRMWARE.value)

        package._jsonobj.firmware[0].environment = 'u-boot-initial-env'
        external = self.root / 'external.bin'
        with external.open('wb') as output:
            output.truncate(0x8c0000)
        for bad_image in (str(external), '../external.bin'):
            with self.subTest(firmware=bad_image):
                package._jsonobj.firmware[0].name = bad_image
                with self.assertRaises(service.UpgradeError) as ctx:
                    package.inspect()
                self.assertEqual(ctx.exception.code, service.ErrorCode.INVALID_FIRMWARE.value)
                with self.assertRaises(service.UpgradeError) as ctx:
                    package.get_file(bad_image)
                self.assertEqual(ctx.exception.code, service.ErrorCode.INVALID_FIRMWARE.value)
                with self.assertRaises(service.UpgradeError) as ctx:
                    package.verify_firmware_signature(bad_image)
                self.assertEqual(ctx.exception.code, service.ErrorCode.INVALID_FIRMWARE.value)

    def test_shared_image_selects_matching_entry(self):
        self.generate()
        package = self.select('SIMATIC IOT2050 Basic')
        other_env = Path(package.get_file_path('basic.env'))
        other_env.write_text('model=basic\n')
        package.extracted_files.append(str(other_env))
        # Simulate an external manifest reusing one binary across two board entries.
        package._jsonobj.firmware = [
            service.Namespace(
                name=self.pg1['name'],
                version='V01.00.00',
                description='first entry',
                type='uboot',
                environment='u-boot-initial-env',
                target_boards=['SIMATIC IOT2050 Advanced'],
            ),
            service.Namespace(
                name=self.pg1['name'],
                version='V02.00.00',
                description='second entry',
                type='uboot',
                environment='basic.env',
                target_boards=['SIMATIC IOT2050 Basic'],
            ),
        ]
        details = package.inspect()
        self.assertEqual(details['target_version'], 'V02.00.00')
        self.assertEqual(details['description'], 'second entry')
        self.assertEqual(package.get_file_name('env'), 'basic.env')

        # Incompatible board must not silently fall back to u-boot-initial-env.
        incompatible = self.select('Unknown Board')
        with self.assertRaises(service.UpgradeError) as ctx:
            incompatible.get_file_name('env')
        self.assertEqual(ctx.exception.code, service.ErrorCode.INVALID_FIRMWARE.value)

    @contextmanager
    def mock_flash(self, backup_size=0x20000):
        with (patch.object(service, 'BoardInfo') as board,
              patch.object(service, 'MtdDevice') as mtd,
              patch.object(service.FirmwareUpdate, 'backup') as backup,
              patch.object(service, 'FlashWriteProtectGuard') as guard,
              patch.object(service.BootloaderFirmware, 'get_flash_write_targets', return_value=[]),
              patch.object(service.BootloaderFirmware, 'write') as write_boot,
              patch.object(service.BootloaderFirmware, 'read', return_value=bytes(0x8c0000))):
            board.return_value.board_name = 'SIMATIC IOT2050 Basic'
            board.return_value.os_info = {'BUILD_ID': 'V02.00.19'}
            mtd.return_value.get_mtd_info.side_effect = lambda i: (
                f'mtd{i}', (0x20000, backup_size)[i], 0x10000, ('env', 'env.backup')[i])
            yield mtd.return_value, backup, guard, write_boot

    def test_env_conversion_failure_precedes_backup_and_flash(self):
        self.pg1['environment'] = 'custom.env'
        (self.inputs / 'custom.env').write_text('model=' + 'x' * 0x20000 + '\n')
        self.generate()
        archive = next(self.root.glob('*.tar.xz'))
        for backup_enabled, outputs in (
            (True, [subprocess.CalledProcessError(1, 'mkenvimage')]),
            (False, [subprocess.CalledProcessError(1, 'mkenvimage')]),
            (True, [Mock(stdout=b'truncated')]),
            (True, [Mock(stdout=bytes(0x20000)), subprocess.CalledProcessError(1, 'mkenvimage')]),
        ):
            with (self.subTest(backup=backup_enabled, outputs=outputs),
                  self.mock_flash(backup_size=0x10000) as (mtd, backup, guard, write_boot),
                  patch.object(service.subprocess, 'run', side_effect=outputs) as run):
                with self.assertRaises(service.UpgradeError) as ctx:
                    service.update_firmware(archive, self.root, reset=True, backup=backup_enabled)
                self.assertEqual(ctx.exception.code, service.ErrorCode.INVALID_FIRMWARE.value)
                self.assertEqual(run.call_count, len(outputs))
                self.assertEqual(Path(run.call_args.args[0][-1]).name, 'custom.env')
                backup.assert_not_called()
                guard.assert_not_called()
                write_boot.assert_not_called()
                mtd.write.assert_not_called()

    def test_prepared_env_reused_for_both_partitions_and_retry(self):
        self.generate()
        image = b'X' * 0x20000
        writes = []
        progress = Mock()

        def write(path, size, erasesize, stream, length):
            writes.append((path, stream.read()))
            if len(writes) == 2:
                raise service.UpgradeError('transient write failure')
            return 0

        def fake_run(cmd, **kwargs):
            if cmd[0] == 'fw_printenv':
                return Mock(stdout='V01.06.01' if '-n' in cmd else 'boot_targets=mmc0')
            self.assertIsInstance(cmd, list)
            self.assertEqual(cmd[0], 'mkenvimage')
            self.assertEqual(cmd[1:-1], ['-s', '131072', '-r', '-o', '-'])
            self.assertIn('boot_targets=mmc0\n', Path(cmd[-1]).read_text())
            self.assertFalse(kwargs.get('shell', False))
            self.assertTrue(kwargs['check'])
            backup.assert_not_called()
            guard.assert_not_called()
            return Mock(stdout=image)

        with (self.mock_flash() as (mtd, backup, guard, write_boot),
              patch.object(service.subprocess, 'run', side_effect=fake_run) as run):
            mtd.write.side_effect = write
            mtd.read.return_value = image
            service.update_firmware(next(self.root.glob('*.tar.xz')), self.root,
                                    preserve_list=['boot_targets'], progress=progress)
        warning, = [c.args[1] for c in progress.call_args_list
                    if c.args[0] == 'security-env-preserve-warning']
        self.assertNotIn('\033', warning)
        self.assertEqual(sum(c.args[0][0] == 'mkenvimage' for c in run.call_args_list), 1)
        backup.assert_called_once()
        self.assertEqual(write_boot.call_count, 2)
        self.assertEqual(writes, [('mtd0', image), ('mtd1', image)] * 2)
        self.assertEqual([c.args[0] for c in mtd.read.call_args_list], ['mtd0', 'mtd1'])

    def test_environment_readback_uses_each_partition_size(self):
        self.generate()
        images = {'mtd0': b'A' * 0x20000, 'mtd1': b'B' * 0x10000}
        prepared = [Mock(stdout=image) for image in images.values()]
        with (self.mock_flash(backup_size=0x10000) as (mtd, backup, guard, write_boot),
              patch.object(service.subprocess, 'run', side_effect=prepared)):
            mtd.write.return_value = 0
            mtd.read.side_effect = lambda path, *args: images[path]
            service.update_firmware(next(self.root.glob('*.tar.xz')), self.root, reset=True)
        self.assertEqual([c.args for c in mtd.read.call_args_list], [
            ('mtd0', 0x20000, 0x10000, 0x20000), ('mtd1', 0x10000, 0x10000, 0x10000)])
        write_boot.assert_called_once()

    def test_corrupt_environment_copy_fails_after_retries(self):
        self.generate()
        image = b'X' * 0x20000
        for device, name in [('mtd0', 'env'), ('mtd1', 'env.backup')]:
            with (self.subTest(partition=name), self.mock_flash() as (mtd, backup, guard, write_boot),
                  patch.object(service.subprocess, 'run', return_value=Mock(stdout=image)) as prepare):
                mtd.write.return_value = 0
                mtd.read.side_effect = lambda path, *args: bytes(len(image)) if path == device else image
                with self.assertRaises(service.UpgradeError) as ctx:
                    service.update_firmware(next(self.root.glob('*.tar.xz')), self.root, reset=True)
                self.assertEqual(ctx.exception.code, service.ErrorCode.FLASHING_FAILED.value)
                self.assertEqual(str(ctx.exception), f'{name} readback verification failed')
                self.assertEqual(write_boot.call_count, 4)
                prepare.assert_called_once()
                backup.assert_called_once()

    def test_short_mtd_io_is_rejected(self):
        device = self.root / 'mtd0'
        device.write_bytes(b'old')
        mtd = service.MtdDevice()
        with self.assertRaisesRegex(service.UpgradeError, 'Short read'):
            mtd.read(device, 4, 4, 4)
        with self.assertRaisesRegex(service.UpgradeError, 'Short read'):
            mtd.write(device, 4, 4, io.BytesIO(b'data'), 4)
        device.write_bytes(b'old!')
        with (patch.object(service.fcntl, 'ioctl'), patch.object(service.os, 'write', return_value=3),
              self.assertRaisesRegex(service.UpgradeError, 'Short write')):
            mtd.write(device, 4, 4, io.BytesIO(b'data'), 4)

    def test_package_write_failure_after_retries_is_a_flash_error(self):
        self.generate()
        with (self.mock_flash() as (mtd, backup, guard, write_boot),
              patch.object(service.subprocess, 'run', return_value=Mock(stdout=bytes(0x20000))),
              self.assertRaises(service.UpgradeError) as ctx):
            write_boot.side_effect = service.UpgradeError('erase failed')
            service.update_firmware(next(self.root.glob('*.tar.xz')), self.root, reset=True)
        self.assertEqual(ctx.exception.code, service.ErrorCode.FLASHING_FAILED.value)
        self.assertEqual(write_boot.call_count, 4)
        backup.assert_called_once()
        mtd.write.assert_not_called()

    def test_worker_env_parsing(self):
        worker_env = self.root / 'worker.env'
        worker_env.write_text(
            '# Trust Center worker settings\n'
            'export TC_HOST=tc.example.internal\n'
            'TC_PORT=8443\n'
            "TC_WORKER='SMPK_WORKER'\n"
            r'TC_KEYSTORE_PASSWD="foo\"baz\\qux"' + '\n'
            "TC_TRUSTSTORE_PASSWD='single $pass #1 \\\"'\n",
            encoding='utf-8',
        )
        parsed = generator.load_worker_env(worker_env)
        self.assertEqual(parsed['TC_HOST'], 'tc.example.internal')
        self.assertEqual(parsed['TC_PORT'], '8443')
        self.assertEqual(parsed['TC_WORKER'], 'SMPK_WORKER')
        self.assertEqual(parsed['TC_KEYSTORE_PASSWD'], 'foo"baz\\qux')
        self.assertEqual(parsed['TC_TRUSTSTORE_PASSWD'], 'single $pass #1 \\"')

        # Missing required key
        missing_env = self.root / 'missing.env'
        missing_env.write_text('TC_HOST=tc.example.internal\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Missing required keys'):
            generator.load_worker_env(missing_env)

        # Malformed assignments must not leak the secret in the exception message.
        for bad_line in (
            'TC_KEYSTORE_PASSWD super-secret\n',
            'TC_KEYSTORE_PASSWD="super-secret-unclosed\n',
            "TC_KEYSTORE_PASSWD='super-secret-unclosed\n",
            'TC_KEYSTORE_PASSWD="super-secret" trailing\n',
        ):
            with self.subTest(line=bad_line):
                bad_env = self.root / 'bad.env'
                bad_env.write_text(bad_line, encoding='utf-8')
                with self.assertRaises(ValueError) as ctx:
                    generator.load_worker_env(bad_env)
                self.assertNotIn('super-secret', str(ctx.exception))

    def test_production_signing(self):
        worker_env = self.root / 'worker.env'
        worker_env.write_text(
            '# Trust Center worker settings\n'
            'TC_HOST=tc.example.internal\n'
            'TC_PORT=8443\n'
            'TC_WORKER=SMPK_WORKER\n'
            'TC_KEYSTORE_PASSWD=plain=pass#1\n'
            'TC_TRUSTSTORE_PASSWD="quoted pass=2#!"\n',
            encoding='utf-8',
        )
        keystore = self.root / 'keystore'
        truststore = self.root / 'truststore'
        signclient = self.root / 'signclient'
        for path in (keystore, truststore, signclient):
            path.write_bytes(b'stub')

        firmware = self.inputs / 'sample.bin'
        firmware.write_bytes(b'firmware-payload')
        captured = {}

        def fake_run(cmd, cwd, check):
            captured['cmd'] = cmd
            captured['cwd'] = cwd
            captured['check'] = check
            infile = Path(cmd[cmd.index('-infile') + 1])
            outfile = Path(cmd[cmd.index('-outfile') + 1])
            captured['digest'] = infile.read_bytes()
            outfile.write_bytes(b'tc-signature')
            return Mock(returncode=0)

        with patch.object(generator.subprocess, 'run', side_effect=fake_run):
            generator.sign_firmware(
                firmware, worker_env, keystore, truststore, signclient, ''
            )

        self.assertFalse(captured['check'])
        self.assertEqual(captured['digest'], hashlib.sha512(b'firmware-payload').digest())
        self.assertEqual(captured['cmd'][captured['cmd'].index('-keystorepwd') + 1], 'plain=pass#1')
        self.assertEqual(captured['cmd'][captured['cmd'].index('-truststorepwd') + 1], 'quoted pass=2#!')
        self.assertEqual(captured['cmd'][captured['cmd'].index('-workerid') + 1], 'SMPK_WORKER')
        self.assertFalse((self.inputs / 'sample.bin.hash').exists())
        self.assertEqual((self.inputs / 'sample.bin.sig').read_bytes(), b'tc-signature')

        (self.inputs / 'sample.bin.sig').unlink()
        with patch.object(generator.subprocess, 'run', return_value=Mock(returncode=2)):
            with self.assertRaises(RuntimeError) as ctx:
                generator.sign_firmware(
                    firmware, worker_env, keystore, truststore, signclient, ''
                )
        self.assertNotIn('plain=pass#1', str(ctx.exception))
        self.assertNotIn('quoted pass=2#!', str(ctx.exception))
        self.assertFalse((self.inputs / 'sample.bin.hash').exists())


if __name__ == '__main__':
    unittest.main()
