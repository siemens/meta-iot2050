# Copyright (c) Siemens AG, 2026
#
# SPDX-License-Identifier: MIT

"""Private Cockpit uploads, retained until FWU has copied the inputs."""

import hashlib
import json
import os
from pathlib import Path
import stat
import time
import uuid

from fwu_client import MAX_FILE_SIZE


class FirmwareError(Exception):
    """A stable error returned through the firmware IPC."""

    def __init__(self, code, message, details=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


class StagingStore:
    def __init__(self, staging_dir='/var/lib/iot2050-cockpit-firmware/staging',
                 max_size=MAX_FILE_SIZE):
        self.staging_dir = Path(staging_dir)
        self.max_size = max_size

    def import_file(self, source_path, label=None):
        source = Path(source_path)
        try:
            flags = os.O_RDONLY
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            source_fd = os.open(source, flags)
            source_stat = os.fstat(source_fd)
        except OSError as error:
            raise FirmwareError("source-unavailable", "Firmware file is unavailable") from error
        if not stat.S_ISREG(source_stat.st_mode):
            os.close(source_fd)
            raise FirmwareError("invalid-source", "Firmware source is not a regular file")
        if source_stat.st_size > self.max_size:
            os.close(source_fd)
            raise FirmwareError("firmware-too-large", "Firmware file exceeds the size limit")

        token = str(uuid.uuid4())
        self.staging_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.staging_dir, 0o700)
        destination = self.staging_dir / token
        digest = hashlib.sha256()
        size = 0
        try:
            with os.fdopen(source_fd, "rb") as input_file, destination.open("xb") as output_file:
                os.chmod(destination, 0o600)
                while True:
                    chunk = input_file.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > self.max_size:
                        raise FirmwareError(
                            "firmware-too-large",
                            "Firmware file exceeds the size limit",
                        )
                    digest.update(chunk)
                    output_file.write(chunk)
        except Exception:
            try:
                os.close(source_fd)
            except OSError:
                pass
            destination.unlink(missing_ok=True)
            raise

        metadata = {
            "token": token,
            "name": Path(label or source.name).name,
            "size": size,
            "sha256": digest.hexdigest(),
            "created_at": time.time(),
            "last_used_at": time.time(),
        }
        metadata_path = self.staging_dir / f"{token}.json"
        try:
            self._write_metadata(metadata_path, metadata)
        except OSError:
            destination.unlink(missing_ok=True)
            metadata_path.with_suffix('.json.tmp').unlink(missing_ok=True)
            raise
        return metadata

    @staticmethod
    def _write_metadata(metadata_path, metadata):
        temporary = metadata_path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(metadata, separators=(",", ":"), sort_keys=True),
            encoding="utf-8",
        )
        os.chmod(temporary, 0o600)
        os.replace(temporary, metadata_path)

    def resolve(self, token):
        _, path, _, metadata = self._metadata(token)
        if not path.is_file():
            raise FirmwareError("staging-not-found", "Staged firmware was not found")
        digest = hashlib.sha256()
        size = 0
        try:
            with path.open("rb") as staged_file:
                for chunk in iter(lambda: staged_file.read(1024 * 1024), b""):
                    size += len(chunk)
                    digest.update(chunk)
        except OSError as error:
            raise FirmwareError(
                "staging-unavailable", "Staged firmware is unavailable") from error
        if size != metadata.get("size") or digest.hexdigest() != metadata.get("sha256"):
            raise FirmwareError(
                "staging-integrity-failed", "Staged firmware integrity check failed")
        return path, metadata

    def _metadata(self, token):
        try:
            normalized = str(uuid.UUID(token))
        except (ValueError, TypeError, AttributeError) as error:
            raise FirmwareError("invalid-staging-token", "Invalid staging token") from error
        path = self.staging_dir / normalized
        metadata_path = self.staging_dir / f"{normalized}.json"
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise FirmwareError("staging-not-found", "Staged firmware was not found") from error
        return normalized, path, metadata_path, metadata

    def list(self):
        if not self.staging_dir.is_dir():
            return []
        entries = []
        for metadata_path in sorted(self.staging_dir.glob("*.json")):
            try:
                entries.append(json.loads(metadata_path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return entries

    def delete(self, token):
        normalized, path, metadata_path, metadata = self._metadata(token)
        path.unlink(missing_ok=True)
        metadata_path.unlink(missing_ok=True)
        return normalized

    def gc(self, older_than_seconds=86400):
        cutoff = time.time() - max(0, int(older_than_seconds))
        deleted = []
        if not self.staging_dir.is_dir():
            return deleted
        for metadata in self.list():
            last_used = metadata.get("last_used_at", metadata.get("created_at", 0))
            if last_used > cutoff:
                continue
            try:
                deleted.append(self.delete(metadata["token"]))
            except FirmwareError:
                continue
        # An interrupted import can leave a UUID file or metadata temporary
        # without a published .json. Leave recent uploads and other files alone.
        for path in self.staging_dir.iterdir():
            token = path.name.removesuffix('.json.tmp')
            try:
                if str(uuid.UUID(token)) != token:
                    continue
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_mtime >= cutoff:
                    continue
                if not (self.staging_dir / f'{token}.json').exists():
                    path.unlink()
                    if path.name == token:
                        deleted.append(token)
            except (ValueError, FileNotFoundError):
                continue
        return deleted
