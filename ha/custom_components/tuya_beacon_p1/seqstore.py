"""Persistent, monotonic per-device sequence numbers for P1 commands.

A P1 device drops a command whose sequence number is not above the last one it accepted
(and, apparently, one too far ahead). The next number is written to disk *before* it is
handed out, so a crash can waste a number but never reuse one. Every read-modify-write
holds an exclusive flock on a side lock file, so several stores (platform blocks,
threads or processes) sharing one file never lose an update.
"""

from __future__ import annotations

import fcntl
import json
import os
import tempfile

from .codec import MAX_SEQUENCE


class SeqStoreError(RuntimeError):
    """The sequence file is unreadable or could not be written."""


class SeqStore:
    """JSON file mapping a device id to the next sequence number to use."""

    def __init__(self, path: str) -> None:
        self._path = path

    def _load(self) -> dict[str, int]:
        try:
            with open(self._path, encoding="utf-8") as handle:
                data = json.load(handle)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as err:
            raise SeqStoreError(f"cannot read sequence file {self._path}: {err}") from err
        if not isinstance(data, dict) or not all(
            isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool) for k, v in data.items()
        ):
            raise SeqStoreError(f"sequence file {self._path} has an unexpected format")
        return data

    def _save(self, data: dict[str, int]) -> None:
        directory = os.path.dirname(self._path) or "."
        try:
            os.makedirs(directory, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".tuya_beacon_p1.", dir=directory)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(data, handle, sort_keys=True)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp, self._path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
            dir_fd = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError as err:
            raise SeqStoreError(f"cannot write sequence file {self._path}: {err}") from err

    def _lock(self) -> int:
        directory = os.path.dirname(self._path) or "."
        try:
            os.makedirs(directory, exist_ok=True)
            fd = os.open(self._path + ".lock", os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
        except OSError as err:
            raise SeqStoreError(f"cannot open lock for {self._path}: {err}") from err
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError as err:
            os.close(fd)
            raise SeqStoreError(f"cannot lock {self._path}: {err}") from err
        return fd

    def reserve(self, device_id: str, floor: int) -> int:
        """Return the sequence number to use now; it is already persisted as used."""
        fd = self._lock()
        try:
            data = self._load()
            seq = max(data.get(device_id, 0), floor)
            if seq > MAX_SEQUENCE:
                raise SeqStoreError("sequence counter exhausted; pair the bulb again")
            data[device_id] = seq + 1
            self._save(data)
            return seq
        finally:
            os.close(fd)  # releases the flock

    def advance(self, device_id: str, floor: int) -> int:
        """Move the next number up to at least `floor` (never down); return the next number."""
        if not 0 <= floor <= MAX_SEQUENCE + 1:
            raise SeqStoreError("sequence floor out of range")
        fd = self._lock()
        try:
            data = self._load()
            nxt = max(data.get(device_id, 0), floor)
            if nxt != data.get(device_id):
                data[device_id] = nxt
                self._save(data)
            return nxt
        finally:
            os.close(fd)

    def peek(self, device_id: str) -> int | None:
        """Next stored number for a device, or None if it has never sent."""
        return self._load().get(device_id)
