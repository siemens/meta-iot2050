# SPDX-License-Identifier: MIT
"""System firmware package contract, shared by the builder and the device."""

import re

IMAGE_SIZE = 0x8C0000
DEFAULT_ENV = 'u-boot-initial-env'
MANIFEST = 'update.conf.json'
SIGNATURE = '.sig'
ASSEMBLED_ENV = 'env_assemble_file'
MAX_MEMBERS = 128
MAX_EXTRACTED_SIZE = 64 * 1024 * 1024
MEMBER_NAME_RE = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.+-]*')

# Only PG1 and PG2 Basic may use images without detached signatures.
UNSIGNED_BOARDS = frozenset({
    'SIMATIC IOT2050-BASIC',
    'SIMATIC IOT2050 Basic',
    'SIMATIC IOT2050-ADVANCED',
    'SIMATIC IOT2050 Advanced',
    'SIMATIC IOT2050 Basic PG2',
})


def check_name(name):
    if not isinstance(name, str) or not MEMBER_NAME_RE.fullmatch(name):
        raise ValueError(f'Invalid package member: {name!r}')


def check_image(name, size):
    if size != IMAGE_SIZE:
        raise ValueError(f'Unexpected size for {name}: {size} bytes, expected {IMAGE_SIZE}')


def check_limits(count, size):
    if count > MAX_MEMBERS:
        raise ValueError(f'Firmware package member count {count} exceeds limit {MAX_MEMBERS}')
    if size > MAX_EXTRACTED_SIZE:
        raise ValueError(
            f'Firmware package extracted size {size} bytes exceeds limit '
            f'{MAX_EXTRACTED_SIZE} bytes'
        )
