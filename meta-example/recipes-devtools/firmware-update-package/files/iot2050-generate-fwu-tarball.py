#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Assemble the flat IOT2050 update archive from staged firmware files."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile


# OTP command slot in k3-am65-iot2050-boot-image.dtsi.
OTP_OFFSET = 0x6C0000
OTP_SIZE = 0x10000
DEFAULT_ENV = 'u-boot-initial-env'


def check_name(name):
    if not isinstance(name, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.+-]*', name):
        raise ValueError(f'Invalid package member: {name!r}')


def prepare(workdir, staging, version):
    manifest = json.loads((workdir / 'update.conf.json.tmpl').read_text())
    if not manifest['firmware']:
        raise ValueError('Empty firmware manifest')

    boards = set()
    reserved = {'update.conf.json', 'env_assemble_file'}
    environments = set()
    images = []
    for entry in manifest['firmware']:
        name = entry['name']
        env = entry.get('environment', DEFAULT_ENV)
        check_name(name)
        check_name(env)
        if entry['type'] != 'uboot':
            raise ValueError(f'Unsupported firmware type for {name}')
        members = {name, name + '.sig', name + '.hash'}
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
        images.append((name, clear_otp))

    for name in environments | {name for name, _ in images}:
        source = workdir / 'firmware' / name
        if source.is_symlink() or not source.is_file() or not source.stat().st_size:
            raise ValueError(f'Missing or invalid input: {source}')
        shutil.copyfile(source, staging / name)

    for name, clear_otp in images:
        if clear_otp:
            image = staging / name
            if image.stat().st_size < OTP_OFFSET + OTP_SIZE:
                raise ValueError(f'Truncated image: {name}')
            with image.open('r+b') as output:
                output.seek(OTP_OFFSET)
                output.write(b'\xff' * OTP_SIZE)

    (staging / 'update.conf.json').write_text(json.dumps(manifest, indent=4) + '\n')
    return [name for name, _ in images]


def generate(workdir, version, *sign_args):
    check_name(version)
    output = workdir / f'IOT2050-FW-Update-PKG-{version}.tar.xz'
    with tempfile.TemporaryDirectory(dir=workdir) as directory:
        staging = Path(directory)
        images = prepare(workdir, staging, version)
        for name in images:
            subprocess.run(['sh', workdir / 'sign-firmware.sh', name, *sign_args],
                           cwd=staging, check=True)
            if not (staging / (name + '.sig')).stat().st_size:
                raise ValueError(f'Empty signature for {name}')
        with tarfile.open(output, 'w:xz') as archive:
            for path in sorted(staging.iterdir()):
                archive.add(path, arcname='./' + path.name)


if __name__ == '__main__':
    generate(Path(sys.argv[1]).resolve(), *sys.argv[2:])
