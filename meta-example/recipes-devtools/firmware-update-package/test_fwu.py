# SPDX-License-Identifier: MIT
"""Exercise the generator and updater together without accessing flash."""

import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
FILES = HERE / 'files'
COMMON = HERE.parents[2] / 'meta/recipes-app/iot2050-firmware-common/files'


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


generator = load(FILES / 'iot2050-generate-fwu-tarball.py')
with patch.object(sys, 'path', [str(COMMON), *sys.path]):
    service = load(HERE.parents[1] / 'recipes-app/iot2050-firmware-update/files/iot2050-fwu-service.py')


class FirmwareTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.inputs = self.root / 'firmware'
        self.inputs.mkdir()
        shutil.copy(FILES / 'sign-firmware.sh', self.root)
        self.template = self.root / 'update.conf.json.tmpl'
        self.manifest = json.loads((FILES / self.template.name).read_text())
        self.pg1, self.pg2 = self.manifest['firmware']
        (self.inputs / self.pg1['name']).write_bytes(b'pg1')
        with (self.inputs / self.pg2['name']).open('wb') as output:
            output.truncate(0x8c0000)
        (self.inputs / 'u-boot-initial-env').write_text('model=standard\n')

    def generate(self):
        self.template.write_text(json.dumps(self.manifest))
        generator.generate(self.root, 'V02.00.19', '', '', '', 'dummy', FILES / 'custMpk.pem')

    def select(self, board):
        archive = next(self.root.glob('*.tar.xz')).open('rb')
        self.addCleanup(archive.close)
        with patch.object(service, 'BoardInfo') as info:
            info.return_value.board_name = board
            info.return_value.os_info = {'BUILD_ID': 'V02.00.19'}
            package = service.FirmwareTarball(archive, None, None, True)
        self.addCleanup(package.close)
        return package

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
        from cryptography.hazmat.primitives import serialization
        key = serialization.load_pem_private_key((FILES / 'custMpk.pem').read_bytes(), None)
        package.PUBLIC_KEY_PATH = self.root / 'public.key'
        package.PUBLIC_KEY_PATH.write_bytes(key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
        for entry in self.manifest['firmware']:
            package.verify_firmware_signature(entry['name'])

    def test_extra_image(self):
        extra = dict(self.pg2, name='extra.bin', environment='extra.env', target_boards=['extra'])
        self.manifest['firmware'].append(extra)
        shutil.copy(self.inputs / self.pg2['name'], self.inputs / 'extra.bin')
        (self.inputs / 'extra.env').write_text('model=extra\n')
        self.generate()
        package = self.select('extra')
        self.assertEqual(package.inspect()['firmware_name'], 'extra.bin')
        self.assertEqual(package.get_file_name('env'), 'extra.env')
        with package.generate_env_firmware([])[1] as env:
            self.assertEqual(env.read(), b'model=extra\n')
        package._jsonobj.firmware[2].environment = '../outside'
        with self.assertRaises(service.UpgradeError):
            package.inspect()

    def test_invalid_inputs(self):
        for change in (dict(name='../image'), dict(name='missing.bin'),
                       dict(target_boards=self.pg1['target_boards']),
                       dict(environment=self.pg1['name'])):
            with self.subTest(change), self.assertRaises(ValueError):
                self.manifest['firmware'][1] = dict(self.pg2, **change)
                self.generate()


if __name__ == '__main__':
    unittest.main()
