"""Minimal Linux Bluetooth management (mgmt) client: Add Advertising only.

The advert is handed to the kernel over the mgmt control channel, exactly like
`btmgmt add-adv`. The kernel schedules it alongside BlueZ's own scanning, so Home
Assistant's Bluetooth stack stays in sync. Raw HCI command injection is deliberately
not supported: it desynchronised and hung a Realtek controller in testing.

Needs CAP_NET_ADMIN (the Home Assistant container already has it for Bluetooth).
"""

from __future__ import annotations

import ctypes
import os
import select
import struct
import time
from typing import Callable, Protocol

AF_BLUETOOTH = 31
SOCK_RAW = 3
SOCK_CLOEXEC = 0o2000000
BTPROTO_HCI = 1
HCI_DEV_NONE = 0xFFFF
HCI_CHANNEL_CONTROL = 3

MGMT_OP_ADD_ADVERTISING = 0x003E
MGMT_EV_CMD_COMPLETE = 0x0001
MGMT_EV_CMD_STATUS = 0x0002

_HEADER = struct.Struct("<HHH")
_ADD_ADV = struct.Struct("<BIHHBB")


class MgmtError(RuntimeError):
    """The kernel rejected a mgmt command."""

    def __init__(self, opcode: int, status: int) -> None:
        super().__init__(f"mgmt opcode 0x{opcode:04x} failed with status 0x{status:02x}")
        self.opcode = opcode
        self.status = status


class Transport(Protocol):
    """What the client needs from a mgmt socket."""

    def write(self, data: bytes) -> None: ...

    def read(self, timeout: float) -> bytes | None: ...

    def close(self) -> None: ...


class _SockaddrHci(ctypes.Structure):
    _fields_ = [("family", ctypes.c_uint16), ("dev", ctypes.c_uint16), ("channel", ctypes.c_uint16)]


class ControlSocket:
    """An AF_BLUETOOTH socket bound to the mgmt control channel."""

    def __init__(self) -> None:
        libc = ctypes.CDLL(None, use_errno=True)
        fd = libc.socket(AF_BLUETOOTH, SOCK_RAW | SOCK_CLOEXEC, BTPROTO_HCI)
        if fd < 0:
            err = ctypes.get_errno()
            raise OSError(err, f"mgmt socket: {os.strerror(err)}")
        addr = _SockaddrHci(AF_BLUETOOTH, HCI_DEV_NONE, HCI_CHANNEL_CONTROL)
        if libc.bind(fd, ctypes.byref(addr), ctypes.sizeof(addr)) != 0:
            err = ctypes.get_errno()
            os.close(fd)
            raise OSError(err, f"mgmt bind: {os.strerror(err)}")
        self._fd = fd

    def write(self, data: bytes) -> None:
        os.write(self._fd, data)

    def read(self, timeout: float) -> bytes | None:
        poller = select.poll()  # poll, not select: works for any fd number
        poller.register(self._fd, select.POLLIN)
        events = poller.poll(max(int(timeout * 1000), 0))
        if not events:
            return None
        revents = events[0][1]
        # A reply can still be queued when the hang-up is reported: read it first.
        if not revents & select.POLLIN and revents & (select.POLLHUP | select.POLLERR | select.POLLNVAL):
            raise OSError("mgmt socket closed")
        packet = os.read(self._fd, 4096)
        if not packet:
            raise OSError("mgmt socket closed")
        return packet

    def close(self) -> None:
        os.close(self._fd)


Opener = Callable[[], Transport]


def adapter_index(adapter: str) -> int:
    """Map 'hci0' to controller index 0."""
    if not adapter.startswith("hci") or not adapter[3:].isdigit():
        raise ValueError(f"invalid adapter name {adapter!r}")
    return int(adapter[3:])


def _command(transport: Transport, opcode: int, index: int, params: bytes, timeout: float) -> bytes:
    transport.write(_HEADER.pack(opcode, index, len(params)) + params)
    deadline = time.monotonic() + timeout
    while (remaining := deadline - time.monotonic()) > 0:
        packet = transport.read(remaining)
        if packet is None:
            continue
        if not packet:
            raise OSError("mgmt socket closed")
        if len(packet) < _HEADER.size + 3:
            continue
        event, ev_index, _length = _HEADER.unpack_from(packet)
        if event not in (MGMT_EV_CMD_COMPLETE, MGMT_EV_CMD_STATUS) or ev_index != index:
            continue
        ev_opcode, status = struct.unpack_from("<HB", packet, _HEADER.size)
        if ev_opcode != opcode:
            continue
        if status != 0:
            raise MgmtError(opcode, status)
        return packet[_HEADER.size + 3 :]
    raise TimeoutError(f"no reply to mgmt opcode 0x{opcode:04x}")


def add_advertising(
    opener: Opener,
    index: int,
    instance: int,
    data: bytes,
    timeout_s: int,
    reply_timeout: float = 3.0,
) -> None:
    """Advertise `data` (legacy, non-connectable, no scan response) for `timeout_s` seconds."""
    if not 1 <= instance <= 255:
        raise ValueError("instance must be 1..255")
    if len(data) > 31:
        raise ValueError("legacy advertising data is at most 31 bytes")
    params = _ADD_ADV.pack(instance, 0, 0, timeout_s, len(data), 0) + data
    transport = opener()
    try:
        _command(transport, MGMT_OP_ADD_ADVERTISING, index, params, reply_timeout)
    finally:
        transport.close()
