"""Send P1 commands, and resync after the bulb rejects one.

A bulb that loses power raises the lowest sequence number it accepts. It then ignores our
commands and answers with an SnReply advert carrying the number it last accepted, which is
how the Smart Life app resyncs. SnReplyWatcher spots those adverts; the controller moves the
counter past that number and resends the rejected commands of the last few seconds once, in order
(a change can take several adverts: switch on, then a colour).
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
# A new advert replaces the previous one on the instance: every advert waits until this long after the last one,
# whatever bulb or call it is for (resends included), so none is cut before a bulb can catch it.
ADVERT_GAP_SECONDS = 1.0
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
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._store = store
        self._advertise = advertise
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.RLock()
        self._recent: dict[str, list[_LastCommand]] = {}
        self._last_advert: float | None = None

    def _send(self, device: Device, cmd: int, payload: bytes) -> int:
        if self._last_advert is not None:
            wait = self._last_advert + ADVERT_GAP_SECONDS - self._clock()
            if wait > 0:
                self._sleep(wait)
        seq = self._store.reserve(device.device_id, device.initial_sequence)
        self._advertise(build_frame(device.mac, cmd, seq, payload, device.key))
        self._last_advert = self._clock()
        return seq

    def send(self, device: Device, cmd: int, payload: bytes) -> int:
        """Send one command; return the sequence number used. Blocking (run in an executor)."""
        with self._lock:
            seq = self._send(device, cmd, payload)
            now = self._clock()
            recent = [c for c in self._recent.get(device.device_id, []) if now - c.sent_at <= RESYNC_WINDOW_SECONDS]
            recent.append(_LastCommand(cmd, payload, seq, now))
            self._recent[device.device_id] = recent
        _LOGGER.debug("Sent P1 cmd 0x%02x to %s with sequence %d", cmd, device.name, seq)
        return seq

    def handle_sn_reply(self, device: Device, accepted: int) -> int | None:
        """The bulb last accepted `accepted`: move past it and resend the recent rejected commands once.

        A command is resent only if it was rejected (its sequence is below `accepted`): an SnReply
        can also answer someone else's command, for example the Smart Life app's, and resending ours
        then would override a newer intent. Commands older than RESYNC_WINDOW_SECONDS are dropped.
        Returns the sequence number of the last resent command, or None. Blocking (run in an executor).
        """
        with self._lock:
            nxt = self._store.advance(device.device_id, accepted + 1)
            now = self._clock()
            recent = [c for c in self._recent.get(device.device_id, []) if now - c.sent_at <= RESYNC_WINDOW_SECONDS]
            # one of ours at or above `accepted` got through, so the bulb is in sync and anything older was
            # superseded: replaying it would undo a newer intent
            accepted_ours = any(c.seq >= accepted for c in recent)
            todo = [] if accepted_ours else [c for c in recent if not c.resent and c.seq < accepted]
            if not todo:
                _LOGGER.info("%s asked for sequence above %d; counter now %d", device.name, accepted, nxt)
                return None
            seq = None
            for cmd in todo:   # _send keeps the gap between adverts
                cmd.resent = True
                seq = self._send(device, cmd.cmd, cmd.payload)
        _LOGGER.warning(
            "%s rejected %d command(s) after a power loss; resynced above %d and resent them (last sequence %d)",
            device.name, len(todo), accepted, seq,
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
