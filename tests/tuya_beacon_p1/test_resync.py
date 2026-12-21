"""Resync after a power loss: SnReply parsing, counter advance and a single resend."""

import os
import tempfile
import unittest

from tuya_beacon_p1 import codec
from tuya_beacon_p1.controller import RESYNC_WINDOW_SECONDS, BeaconController, Device, SnReplyWatcher
from tuya_beacon_p1.seqstore import SeqStore

MAC = bytes.fromhex("dc23509fa49a")  # synthetic
KEY = b"jngwRugsvwtGN00a"  # public beacon-cooked test key, not a device key
DEVICE = Device(name="Test bulb", mac=MAC, key=KEY, initial_sequence=100)


def device_advert(seq, data, cmd=codec.CMD_STATUS, mac=MAC, key=KEY):
    """Manufacturer data (after the company id) as a P1 bulb broadcasts it."""
    plain = seq.to_bytes(4, "big") + data.ljust(12, b"\0")
    return bytes([cmd]) + mac + seq.to_bytes(4, "big") + codec.xxtea_encrypt(plain, key)


def sn_reply(seq, accepted):
    return device_advert(seq, b"\x00" + accepted.to_bytes(3, "big") + b"\xff\xff\xff")


class ParseTest(unittest.TestCase):
    def test_decrypt_inverts_encrypt(self):
        block = bytes(range(16))
        self.assertEqual(codec.xxtea_decrypt(codec.xxtea_encrypt(block, KEY), KEY), block)

    def test_parses_an_sn_reply(self):
        cmd, seq, data = codec.parse_device_advert(sn_reply(160077, 40001), MAC, KEY)
        self.assertEqual((cmd, seq), (4, 160077))
        self.assertEqual(codec.sn_reply_floor(cmd, data), 40001)

    def test_status_advert_is_not_an_sn_reply(self):
        cmd, _seq, data = codec.parse_device_advert(device_advert(160078, b"\x02"), MAC, KEY)
        self.assertIsNone(codec.sn_reply_floor(cmd, data))
        self.assertIsNone(codec.sn_reply_floor(6, b"\x00\x00\x9c\x41"))

    def test_rejects_other_mac_wrong_key_and_short_payload(self):
        self.assertIsNone(codec.parse_device_advert(sn_reply(5, 9), bytes(6), KEY))
        self.assertIsNone(codec.parse_device_advert(sn_reply(5, 9), MAC, b"0123456789abcdef"))
        self.assertIsNone(codec.parse_device_advert(sn_reply(5, 9)[:26], MAC, KEY))

    def test_rejects_a_header_sequence_that_does_not_match_the_block(self):
        forged = bytearray(sn_reply(5, 9))
        forged[10] ^= 1  # change the clear-text sequence only
        self.assertIsNone(codec.parse_device_advert(bytes(forged), MAC, KEY))


class WatcherTest(unittest.TestCase):
    def test_reports_each_new_sn_reply_once(self):
        watcher = SnReplyWatcher(DEVICE)
        self.assertEqual(watcher.feed(sn_reply(10, 40001)), 40001)
        self.assertIsNone(watcher.feed(sn_reply(10, 40001)))  # repeated advert
        self.assertIsNone(watcher.feed(device_advert(11, b"\x02")))
        self.assertEqual(watcher.feed(sn_reply(12, 40001)), 40001)
        # an advert counter that went back (bulb reset) must not silence resync forever
        self.assertEqual(watcher.feed(sn_reply(3, 40001)), 40001)

    def test_ignores_garbage_and_forgeries(self):
        watcher = SnReplyWatcher(DEVICE)
        self.assertIsNone(watcher.feed(b"\x04" + bytes(26)))
        self.assertIsNone(watcher.feed(device_advert(10, b"\x00\x00\x9c\x41", key=b"0123456789abcdef")))


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class ControllerResyncTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = SeqStore(os.path.join(self._tmp.name, "seq.json"))
        self.sent = []
        self.clock = FakeClock()
        self.controller = BeaconController(self.store, self.sent.append, clock=self.clock, sleep=self.clock.sleep)

    def tearDown(self):
        self._tmp.cleanup()

    def plain(self, frame):
        return codec.xxtea_decrypt(frame[15:], KEY)

    def test_resends_the_rejected_command_above_the_accepted_number(self):
        self.controller.send(DEVICE, 7, codec.onoff_payload(False))  # uses 100, rejected
        self.clock.now += 4
        seq = self.controller.handle_sn_reply(DEVICE, 40001)
        self.assertEqual(seq, 40002)
        self.assertEqual(len(self.sent), 2)
        plain = self.plain(self.sent[1])
        self.assertEqual(int.from_bytes(plain[2:5], "big"), 40002)
        self.assertEqual(plain[5:9], codec.onoff_payload(False))
        self.assertEqual(self.store.peek(DEVICE.device_id), 40003)
        self.assertEqual(self.controller.send(DEVICE, 7, codec.onoff_payload(True)), 40003)

    def test_resends_only_once_per_command(self):
        self.controller.send(DEVICE, 7, codec.onoff_payload(True))
        self.assertIsNotNone(self.controller.handle_sn_reply(DEVICE, 40001))
        self.assertIsNone(self.controller.handle_sn_reply(DEVICE, 40001))
        self.assertIsNone(self.controller.handle_sn_reply(DEVICE, 50000))  # even if it looks rejected again
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(self.store.peek(DEVICE.device_id), 50001)  # still moves forward

    def test_no_recent_command_only_advances(self):
        self.assertIsNone(self.controller.handle_sn_reply(DEVICE, 40001))
        self.assertEqual(self.store.peek(DEVICE.device_id), 40002)
        self.controller.send(DEVICE, 7, codec.onoff_payload(True))  # uses 40002
        self.clock.now += RESYNC_WINDOW_SECONDS + 1
        self.assertIsNone(self.controller.handle_sn_reply(DEVICE, 40001))  # too late: no resend
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.store.peek(DEVICE.device_id), 40003)

    def test_no_resend_when_our_command_was_accepted(self):
        # Our command (100) was accepted; the SnReply answers another sender (e.g. the app).
        self.controller.send(DEVICE, 7, codec.onoff_payload(False))
        self.assertIsNone(self.controller.handle_sn_reply(DEVICE, 100))
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.store.peek(DEVICE.device_id), 101)

    def test_resends_the_newest_command(self):
        self.controller.send(DEVICE, 7, codec.onoff_payload(True))
        self.controller.send(DEVICE, 7, codec.onoff_payload(False))
        self.controller.handle_sn_reply(DEVICE, 40001)
        self.assertEqual(self.plain(self.sent[-1])[5:9], codec.onoff_payload(False))

    def test_late_duplicate_sn_reply_does_not_resend_a_newer_command(self):
        self.controller.send(DEVICE, 7, codec.onoff_payload(True))
        self.controller.handle_sn_reply(DEVICE, 40001)  # resent with 40002
        self.controller.send(DEVICE, 7, codec.onoff_payload(False))  # 40003
        self.assertIsNone(self.controller.handle_sn_reply(DEVICE, 40001))
        self.assertEqual(len(self.sent), 3)

    def test_never_moves_backwards(self):
        self.store.advance(DEVICE.device_id, 90000)
        self.controller.send(DEVICE, 7, codec.onoff_payload(True))  # uses 90000, above the floor: accepted
        self.assertIsNone(self.controller.handle_sn_reply(DEVICE, 40001))
        self.assertEqual(self.store.peek(DEVICE.device_id), 90001)  # not pulled back to 40002

    def test_a_new_command_can_be_resent_again(self):
        self.controller.send(DEVICE, 7, codec.onoff_payload(True))
        self.controller.handle_sn_reply(DEVICE, 40001)
        self.controller.send(DEVICE, 7, codec.onoff_payload(False))  # 40003, then another power loss
        self.assertIsNotNone(self.controller.handle_sn_reply(DEVICE, 80001))


class AdvanceTest(unittest.TestCase):
    def test_advance_is_forward_only_and_persisted(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SeqStore(os.path.join(tmp, "seq.json"))
            self.assertEqual(store.advance("a", 500), 500)
            self.assertEqual(store.advance("a", 10), 500)
            self.assertEqual(SeqStore(os.path.join(tmp, "seq.json")).reserve("a", 0), 500)
            with self.assertRaises(Exception):
                store.advance("a", -1)



class BatchResyncTest(unittest.TestCase):
    """A change sent as several adverts (switch on, then a colour) is resent whole after a power cut."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = SeqStore(os.path.join(self._tmp.name, "seq.json"))
        self.sent, self.slept = [], []
        self.clock = FakeClock()
        self.controller = BeaconController(self.store, self.sent.append, clock=self.clock, sleep=self.slept.append)

    def tearDown(self):
        self._tmp.cleanup()

    def payload(self, frame):
        return codec.xxtea_decrypt(frame[15:], KEY)[5:]

    def test_resends_every_rejected_frame_in_order_with_gaps(self):
        on, colour = codec.onoff_payload(True), codec.hsv_payload(0, 100, 100)
        self.controller.send(DEVICE, 7, on)
        self.clock.now += 1
        self.controller.send(DEVICE, 7, colour)
        self.clock.now += 4
        self.assertIsNotNone(self.controller.handle_sn_reply(DEVICE, 40001))
        self.assertEqual(len(self.sent), 4)
        self.assertTrue(self.payload(self.sent[2]).startswith(on))
        self.assertTrue(self.payload(self.sent[3]).startswith(colour))
        self.assertEqual(len(self.slept), 1)   # a gap between the two resent adverts

    def test_frames_older_than_the_window_are_not_resent(self):
        self.controller.send(DEVICE, 7, codec.onoff_payload(True))
        self.clock.now += RESYNC_WINDOW_SECONDS + 1
        self.controller.send(DEVICE, 7, codec.hsv_payload(0, 100, 100))
        self.clock.now += 1
        self.controller.handle_sn_reply(DEVICE, 40001)
        self.assertEqual(len(self.sent), 3)
        self.assertTrue(self.payload(self.sent[2]).startswith(codec.hsv_payload(0, 100, 100)))

    def test_nothing_is_resent_when_a_newer_command_of_ours_was_accepted(self):
        # OFF (100) then ON (101); the bulb reports 101 accepted: replaying OFF would undo the newer intent.
        self.controller.send(DEVICE, 7, codec.onoff_payload(False))
        self.clock.now += 1
        self.controller.send(DEVICE, 7, codec.onoff_payload(True))
        self.assertIsNone(self.controller.handle_sn_reply(DEVICE, 101))
        self.assertEqual(len(self.sent), 2)


class AdvertGapTest(unittest.TestCase):
    """A new advert replaces the previous one on the instance, so adverts keep a minimum gap, resends included."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = SeqStore(os.path.join(self._tmp.name, "seq.json"))
        self.clock, self.slept = FakeClock(), []
        def sleep(seconds):
            self.slept.append(seconds)
            self.clock.now += seconds
        self.controller = BeaconController(self.store, lambda frame: None, clock=self.clock, sleep=sleep)

    def tearDown(self):
        self._tmp.cleanup()

    def test_back_to_back_sends_wait_for_the_gap(self):
        self.controller.send(DEVICE, 7, codec.onoff_payload(True))
        self.controller.send(DEVICE, 7, codec.hsv_payload(0, 100, 100))
        self.assertEqual(self.slept, [1.0])

    def test_no_wait_once_the_gap_has_passed(self):
        self.controller.send(DEVICE, 7, codec.onoff_payload(True))
        self.clock.now += 2
        self.controller.send(DEVICE, 7, codec.onoff_payload(False))
        self.assertEqual(self.slept, [])


if __name__ == "__main__":
    unittest.main()
