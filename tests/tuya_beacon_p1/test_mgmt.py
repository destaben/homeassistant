"""mgmt client: exact Add Advertising bytes and reply handling, with a fake kernel socket."""

import inspect
import socket
import struct
import time
import unittest

from tuya_beacon_p1 import mgmt

DATA = bytes(range(31))


def complete(opcode, status, index=0, event=mgmt.MGMT_EV_CMD_COMPLETE):
    params = struct.pack("<HB", opcode, status)
    return struct.pack("<HHH", event, index, len(params)) + params


class FakeTransport:
    def __init__(self, replies):
        self.replies = list(replies)
        self.written = []
        self.closed = False

    def write(self, data):
        self.written.append(data)

    def read(self, timeout):
        return self.replies.pop(0) if self.replies else None

    def close(self):
        self.closed = True


class AddAdvertisingTest(unittest.TestCase):
    def send(self, replies, **kwargs):
        transport = FakeTransport(replies)
        args = {"index": 0, "instance": 5, "data": DATA, "timeout_s": 3, "reply_timeout": 0.2, **kwargs}
        try:
            mgmt.add_advertising(lambda: transport, **args)
        finally:
            self.transport = transport

    def test_writes_exact_command(self):
        self.send([complete(0x003E, 0)])
        expected = (
            struct.pack("<HHH", 0x003E, 0, 11 + 31)
            + struct.pack("<BIHHBB", 5, 0, 0, 3, 31, 0)
            + DATA
        )
        self.assertEqual(self.transport.written, [expected])
        self.assertTrue(self.transport.closed)

    def test_uses_controller_index(self):
        self.send([complete(0x003E, 0, index=1)], index=1)
        self.assertEqual(struct.unpack_from("<H", self.transport.written[0], 2)[0], 1)

    def test_error_status_raises(self):
        with self.assertRaises(mgmt.MgmtError) as ctx:
            self.send([complete(0x003E, 0x14, event=mgmt.MGMT_EV_CMD_STATUS)])
        self.assertEqual(ctx.exception.status, 0x14)
        self.assertTrue(self.transport.closed)

    def test_skips_unrelated_events(self):
        # Each decoy would end the call early (success or error) if its filter were missing.
        other_event = struct.pack("<HHH", 0x0023, 0, 3) + struct.pack("<HB", 0x003E, 0x14)
        other_opcode = complete(0x0004, 0x14)
        other_index = complete(0x003E, 0x14, index=1)
        self.send([other_event, other_opcode, other_index, b"\x01", complete(0x003E, 0)])
        self.assertEqual(self.transport.replies, [])

    def test_stops_at_the_first_matching_reply(self):
        self.send([complete(0x003E, 0), complete(0x003E, 0x14)])
        self.assertEqual(len(self.transport.replies), 1)

    def test_no_reply_times_out(self):
        with self.assertRaises(TimeoutError):
            self.send([])
        self.assertTrue(self.transport.closed)

    def test_rejects_oversized_data(self):
        with self.assertRaises(ValueError):
            mgmt.add_advertising(lambda: FakeTransport([]), 0, 5, bytes(32), 3)


class ClosedSocketTest(unittest.TestCase):
    def test_read_raises_on_hangup_instead_of_returning_eof(self):
        local, peer = socket.socketpair()
        self.addCleanup(local.close)
        self.addCleanup(peer.close)
        peer.close()
        sock = object.__new__(mgmt.ControlSocket)
        sock._fd = local.fileno()
        started = time.monotonic()
        with self.assertRaisesRegex(OSError, "mgmt socket closed"):
            sock.read(5)
        self.assertLess(time.monotonic() - started, 1.0)

    def test_command_fails_fast_on_eof(self):
        transport = FakeTransport([b"", b"", b""])
        started = time.monotonic()
        with self.assertRaisesRegex(OSError, "mgmt socket closed"):  # not the TimeoutError of a busy wait
            mgmt.add_advertising(lambda: transport, 0, 5, DATA, 3, reply_timeout=5)
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertTrue(transport.closed)


    def test_read_returns_a_reply_queued_before_the_hangup(self):
        local, peer = socket.socketpair()
        self.addCleanup(local.close)
        self.addCleanup(peer.close)
        peer.send(b"reply")
        peer.close()
        sock = object.__new__(mgmt.ControlSocket)
        sock._fd = local.fileno()
        self.assertEqual(sock.read(1), b"reply")
        with self.assertRaisesRegex(OSError, "mgmt socket closed"):
            sock.read(1)


class AdapterIndexTest(unittest.TestCase):
    def test_parses(self):
        self.assertEqual(mgmt.adapter_index("hci0"), 0)
        self.assertEqual(mgmt.adapter_index("hci12"), 12)

    def test_rejects(self):
        for name in ("hci", "bt0", "hci0a", ""):
            with self.subTest(name=name), self.assertRaises(ValueError):
                mgmt.adapter_index(name)


class ChannelPolicyTest(unittest.TestCase):
    def test_only_the_control_channel_is_bound(self):
        self.assertEqual(mgmt.HCI_CHANNEL_CONTROL, 3)
        source = inspect.getsource(mgmt.ControlSocket.__init__)
        self.assertIn("HCI_CHANNEL_CONTROL", source)
        module = inspect.getsource(mgmt)
        for forbidden in ("HCI_CHANNEL_RAW", "HCI_CHANNEL_USER", "HCI_CHANNEL_MONITOR"):
            self.assertNotIn(forbidden, module)


if __name__ == "__main__":
    unittest.main()
