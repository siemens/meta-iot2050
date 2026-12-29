#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Assemble and sign the flat IOT2050 update archive from staged firmware."""

import hashlib
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile


import fwu_package as pkg

# OTP command slot in k3-am65-iot2050-boot-image.dtsi.
OTP_OFFSET = 0x6C0000
OTP_SIZE = 0x10000
REQUIRED_TC_KEYS = (
    'TC_HOST',
    'TC_PORT',
    'TC_WORKER',
    'TC_KEYSTORE_PASSWD',
    'TC_TRUSTSTORE_PASSWD',
)


def load_worker_env(path):
    env_path = Path(path)
    if not path or not env_path.is_file():
        raise ValueError(f'Worker env file not provided or does not exist: {path}')
    values = {}
    for number, raw_line in enumerate(env_path.read_text(encoding='utf-8').splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith('#'):
            continue
        key, sep, value = line.removeprefix('export ').partition('=')
        if not sep:
            raise ValueError(f'Invalid assignment at {env_path}:{number}')
        value = value.strip()
        if value.startswith(("'", '"')):
            tokens = shlex.split(value, comments=False, posix=True)
            if len(tokens) != 1:
                raise ValueError(f'Invalid quoted value at {env_path}:{number}')
            value = tokens[0]
        values[key.strip()] = value
    missing = [key for key in REQUIRED_TC_KEYS if not values.get(key)]
    if missing:
        raise ValueError(f'Missing required keys in {env_path}: {", ".join(missing)}')
    return values


def sign_firmware(firmware_path, worker_env_file, keystore_path,
                  truststore_path, sign_client_bin, dummy_key_path):
    firmware_path = Path(firmware_path)
    output_sig = firmware_path.with_name(firmware_path.name + pkg.SIGNATURE)
    print(f'Signing firmware binary: {firmware_path.name}')

    if sign_client_bin == 'dummy':
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding

        key_path = Path(dummy_key_path)
        print(f'Signing with dummy key: {key_path}')
        if not dummy_key_path or not key_path.is_file():
            raise ValueError(f'Dummy key file not found at {dummy_key_path}')
        private_key = serialization.load_pem_private_key(
            key_path.read_bytes(), password=None
        )
        signature = private_key.sign(
            firmware_path.read_bytes(), padding.PKCS1v15(), hashes.SHA512()
        )
        output_sig.write_bytes(signature)
    else:
        client_path = Path(sign_client_bin)
        if not sign_client_bin or not client_path.is_file():
            raise ValueError(f'Sign client not provided or does not exist: {sign_client_bin}')
        for label, cred in (('Keystore', keystore_path), ('Truststore', truststore_path)):
            if not cred or not Path(cred).is_file():
                raise ValueError(f'{label} file not provided or does not exist: {cred}')

        env = load_worker_env(worker_env_file)
        hash_file = firmware_path.with_name(firmware_path.name + '.hash')
        hash_file.write_bytes(hashlib.sha512(firmware_path.read_bytes()).digest())
        try:
            result = subprocess.run(
                [
                    str(client_path), 'signdocument', '-signrequest',
                    '-workerid', env['TC_WORKER'],
                    '-infile', str(hash_file),
                    '-outfile', str(output_sig),
                    '-host', env['TC_HOST'],
                    '-port', env['TC_PORT'],
                    '-keystore', str(keystore_path),
                    '-keystorepwd', env['TC_KEYSTORE_PASSWD'],
                    '-truststore', str(truststore_path),
                    '-truststorepwd', env['TC_TRUSTSTORE_PASSWD'],
                    '-metadata', 'CLIENTSIDE_HASHDIGESTALGORITHM=SHA-512',
                    '-metadata', 'USING_CLIENTSUPPLIED_HASH=true',
                ],
                cwd=firmware_path.parent,
                check=False,
            )
            if result.returncode != 0:
                raise RuntimeError(
                    f'Sign client failed with exit status {result.returncode} '
                    f'for {firmware_path.name}'
                )
        finally:
            hash_file.unlink(missing_ok=True)

    if not output_sig.is_file() or not output_sig.stat().st_size:
        raise ValueError(f'Empty signature for {firmware_path.name}')
    print(f'Signature written to {output_sig.name}')


def prepare(workdir, staging, version):
    manifest = json.loads((workdir / 'update.conf.json.tmpl').read_text(encoding='utf-8'))
    if not manifest['firmware']:
        raise ValueError('Empty firmware manifest')

    boards = set()
    reserved = {pkg.MANIFEST, pkg.ASSEMBLED_ENV}
    environments = set()
    images = []
    for entry in manifest['firmware']:
        name = entry['name']
        env = entry.get('environment', pkg.DEFAULT_ENV)
        pkg.check_name(name)
        pkg.check_name(env)
        if entry['type'] != 'uboot':
            raise ValueError(f'Unsupported firmware type for {name}')
        members = {name, name + pkg.SIGNATURE, name + '.hash'}
        if members & (reserved | environments) or env in reserved | members:
            raise ValueError(f'Conflicting package members: {name}, {env}')
        reserved.update(members)
        environments.add(env)
        targets = entry['target_boards']
        if not isinstance(targets, list) or not targets:
            raise ValueError(f'Missing target boards for {name}')
        for board in targets:
            if not isinstance(board, str) or not board or board in boards:
                raise ValueError(f'Invalid or ambiguous target board: {board!r}')
            boards.add(board)

        for key in ('version', 'description'):
            entry[key] = entry[key].replace('@VERSION@', version)
        clear_otp = entry.pop('clear_otp_block', False)
        if not isinstance(clear_otp, bool):
            raise ValueError(f'Invalid clear_otp_block for {name}')
        needs_sig = not set(targets).issubset(pkg.UNSIGNED_BOARDS)
        images.append((name, clear_otp, needs_sig))

    image_names = {name for name, _, _ in images}
    for name in environments | image_names:
        source = workdir / 'firmware' / name
        if source.is_symlink() or not source.is_file():
            raise ValueError(f'Missing or invalid input: {source}')
        size = source.stat().st_size
        if name in image_names:
            pkg.check_image(name, size)
        if not size:
            raise ValueError(f'Empty environment: {source}')
        shutil.copyfile(source, staging / name)

    for name, clear_otp, _ in images:
        if clear_otp:
            with (staging / name).open('r+b') as output:
                output.seek(OTP_OFFSET)
                output.write(b'\xff' * OTP_SIZE)

    (staging / pkg.MANIFEST).write_text(
        json.dumps(manifest, indent=4) + '\n', encoding='utf-8'
    )
    return [name for name, _, needs_sig in images if needs_sig]


def check_package_limits(members, pending_signatures=0):
    """Check the flat package against the updater's member and byte limits."""
    count = len(members) + pending_signatures
    total = 0
    for path in members:
        if path.is_symlink() or not path.is_file():
            raise ValueError(f'Invalid staged package member: {path.name}')
        total += path.stat().st_size
    pkg.check_limits(count, total)


def generate(workdir, version, *sign_args):
    pkg.check_name(version)
    output = workdir / f'IOT2050-FW-Update-PKG-{version}.tar.xz'
    with tempfile.TemporaryDirectory(dir=workdir) as directory:
        staging = Path(directory)
        images = prepare(workdir, staging, version)
        if images:
            # Avoid signing a package that already exceeds the device limits.
            check_package_limits(list(staging.iterdir()), pending_signatures=len(images))
            for name in images:
                sign_firmware(staging / name, *sign_args)
        members = sorted(staging.iterdir())
        check_package_limits(members)
        with tarfile.open(output, 'w:xz') as archive:
            for path in members:
                archive.add(path, arcname='./' + path.name)


if __name__ == '__main__':
    generate(Path(sys.argv[1]).resolve(), *sys.argv[2:])
