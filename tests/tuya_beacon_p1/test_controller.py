"""Controller: reserve before send, never reuse a number, never overlap sends."""

import threading
import time
import unittest

from tuya_beacon_p1 import codec
from tuya_beacon_p1.controller import BeaconController, Device

DEVICE = Device(name="Test bulb", mac=bytes.fromhex("dc23509fa49a"), key=b"jngwRugsvwtGN00a", initial_sequence=50)


class FakeStore:
    def __init__(self):
        self.next = {}
        self.events = []

    def reserve(self, device_id, floor):
        seq = max(self.next.get(device_id, 0), floor)
        self.next[device_id] = seq + 1
        self.events.append(("reserve", seq))
        return seq


class ControllerTest(unittest.TestCase):
    def test_reserves_before_sending_the_matching_frame(self):
        store = FakeStore()
        sent = []

        def advertise(frame):
            store.events.append(("send", frame))
            sent.append(frame)

        seq = BeaconController(store, advertise).send(DEVICE, 7, codec.onoff_payload(True))
        self.assertEqual(seq, 50)
        self.assertEqual([e[0] for e in store.events], ["reserve", "send"])
        self.assertEqual(sent, [codec.build_frame(DEVICE.mac, 7, 50, codec.onoff_payload(True), DEVICE.key)])

    def test_failed_send_does_not_roll_back(self):
        store = FakeStore()

        def broken(frame):
            raise OSError("radio busy")

        controller = BeaconController(store, broken)
        with self.assertRaises(OSError):
            controller.send(DEVICE, 7, codec.onoff_payload(True))
        ok = BeaconController(store, lambda frame: None)
        self.assertEqual(ok.send(DEVICE, 7, codec.onoff_payload(False)), 51)

    def test_concurrent_sends_never_share_a_number_or_overlap(self):
        store = FakeStore()
        active = []
        overlaps = []

        def advertise(frame):
            active.append(frame)
            if len(active) > 1:
                overlaps.append(len(active))
            time.sleep(0.01)
            active.remove(frame)

        controller = BeaconController(store, advertise, sleep=lambda seconds: None)   # serialisation, not timing
        results = []
        threads = [
            threading.Thread(target=lambda: results.append(controller.send(DEVICE, 7, codec.onoff_payload(True))))
            for _ in range(8)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), list(range(50, 58)))
        self.assertEqual(overlaps, [])

    def test_repr_hides_the_key_and_mac(self):
        text = repr(DEVICE).lower()
        self.assertNotIn("jngwrugsvwtgn00a", text)
        self.assertNotIn(DEVICE.mac.hex(":"), text)
        self.assertNotIn(DEVICE.mac.hex(), text)


if __name__ == "__main__":
    unittest.main()
