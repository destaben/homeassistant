"""Send P1 commands: reserve a sequence number, build the frame, advertise it."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Callable

from .codec import build_frame

_LOGGER = logging.getLogger(__name__)

ADVERTISE_SECONDS = 3


@dataclass(frozen=True)
class Device:
    """One P1 bulb. `key` is the device localKey (16 ASCII bytes)."""

    name: str
    mac: bytes
    key: bytes
    initial_sequence: int

    @property
    def device_id(self) -> str:
        return self.mac.hex()

    def __repr__(self) -> str:  # never leak the key or the MAC into logs or tracebacks
        return f"Device(name={self.name!r})"


class BeaconController:
    """Serialises sends on one adapter so sequence numbers and adverts never interleave."""

    def __init__(
        self,
        store,
        advertise: Callable[[bytes], None],
    ) -> None:
        self._store = store
        self._advertise = advertise
        self._lock = threading.Lock()

    def send(self, device: Device, cmd: int, payload: bytes) -> int:
        """Send one command; return the sequence number used. Blocking (run in an executor)."""
        with self._lock:
            seq = self._store.reserve(device.device_id, device.initial_sequence)
            frame = build_frame(device.mac, cmd, seq, payload, device.key)
            self._advertise(frame)
        _LOGGER.debug("Sent P1 cmd 0x%02x to %s with sequence %d", cmd, device.name, seq)
        return seq
