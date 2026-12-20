"""Send P1 commands, and resync after the bulb rejects one.

A bulb that loses power raises the lowest sequence number it accepts. It then ignores our
commands and answers with an SnReply advert carrying the number it last accepted, which is
how the Smart Life app resyncs. SnReplyWatcher spots those adverts; the controller moves the
counter past that number and resends the rejected command once.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from .codec import build_frame, parse_device_advert, sn_reply_floor

_LOGGER = logging.getLogger(__name__)

ADVERTISE_SECONDS = 3
RESYNC_WINDOW_SECONDS = 10.0  # the SnReply arrives ~4 s after a rejected command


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


@dataclass
class _LastCommand:
    cmd: int
    payload: bytes
    seq: int
    sent_at: float
    resent: bool = False


class BeaconController:
    """Serialises sends on one adapter so sequence numbers and adverts never interleave."""

    def __init__(
        self,
        store,
        advertise: Callable[[bytes], None],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._store = store
        self._advertise = advertise
        self._clock = clock
        self._lock = threading.RLock()
        self._last: dict[str, _LastCommand] = {}

    def _send(self, device: Device, cmd: int, payload: bytes) -> int:
        seq = self._store.reserve(device.device_id, device.initial_sequence)
        self._advertise(build_frame(device.mac, cmd, seq, payload, device.key))
        return seq

    def send(self, device: Device, cmd: int, payload: bytes) -> int:
        """Send one command; return the sequence number used. Blocking (run in an executor)."""
        with self._lock:
            seq = self._send(device, cmd, payload)
            self._last[device.device_id] = _LastCommand(cmd, payload, seq, self._clock())
        _LOGGER.debug("Sent P1 cmd 0x%02x to %s with sequence %d", cmd, device.name, seq)
        return seq

    def handle_sn_reply(self, device: Device, accepted: int) -> int | None:
        """The bulb last accepted `accepted`: move past it and resend the last command once.

        The command is resent only if it was rejected (its sequence is below `accepted`):
        an SnReply can also answer someone else's command, for example the Smart Life app's,
        and resending ours then would override a newer intent. Returns the sequence number of
        the resent command, or None. Blocking (run in an executor).
        """
        with self._lock:
            nxt = self._store.advance(device.device_id, accepted + 1)
            last = self._last.get(device.device_id)
            if (
                last is None
                or last.resent
                or last.seq >= accepted
                or self._clock() - last.sent_at > RESYNC_WINDOW_SECONDS
            ):
                _LOGGER.info("%s asked for sequence above %d; counter now %d", device.name, accepted, nxt)
                return None
            last.resent = True
            seq = self._send(device, last.cmd, last.payload)
        _LOGGER.warning(
            "%s rejected a command after a power loss; resynced above %d and resent it with sequence %d",
            device.name, accepted, seq,
        )
        return seq


@dataclass
class SnReplyWatcher:
    """Turns a bulb's manufacturer-data adverts into SnReply floors (HA-free, testable)."""

    device: Device
    _last_seq: int = field(default=-1, repr=False)

    def feed(self, payload: bytes) -> int | None:
        """Return the accepted sequence from a new, authentic SnReply advert, else None."""
        parsed = parse_device_advert(payload, self.device.mac, self.device.key)
        if parsed is None:
            return None
        cmd, seq, data = parsed
        if seq == self._last_seq:  # the same advert reported again
            return None
        self._last_seq = seq
        return sn_reply_floor(cmd, data)
