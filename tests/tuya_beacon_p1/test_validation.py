"""Config checks: accept valid values, reject bad ones without echoing them (they are secrets)."""

import unittest

from tuya_beacon_p1.validation import (
    check_adapter,
    check_hue_map,
    check_local_key,
    check_mac,
    check_white_range,
)

KEY_CANARY = "LEAKCANARY_17CHR"  # 16 characters; variants below must never appear in errors


class CheckLocalKeyTest(unittest.TestCase):
    def test_accepts_16_ascii_characters(self):
        self.assertEqual(check_local_key(KEY_CANARY), KEY_CANARY)

    def test_rejects_without_echoing_the_value(self):
        for bad in (KEY_CANARY + "X", KEY_CANARY[:15], KEY_CANARY[:15] + "é", 1234567890123456, None):
            with self.subTest(bad=type(bad).__name__), self.assertRaises(ValueError) as ctx:
                check_local_key(bad)
            message = str(ctx.exception)
            self.assertNotIn("LEAKCANARY", message)
            self.assertNotIn("1234567890", message)
            self.assertIsNone(ctx.exception.__cause__)


class CheckMacTest(unittest.TestCase):
    def test_accepts_and_normalises(self):
        self.assertEqual(check_mac("dc:23:50:9f:a4:9a"), "DC:23:50:9F:A4:9A")

    def test_rejects_without_echoing_the_value(self):
        for bad in ("ZZ:LEAK:MAC", "DC:23:50:9F:A4", "DC:23:50:9F:A4:9A:00", 12, None):
            with self.subTest(bad=repr(bad)), self.assertRaises(ValueError) as ctx:
                check_mac(bad)
            self.assertEqual(str(ctx.exception), "invalid MAC address")
            self.assertIsNone(ctx.exception.__cause__)


class CheckAdapterTest(unittest.TestCase):
    def test_accepts(self):
        self.assertEqual(check_adapter("hci1"), "hci1")

    def test_rejects(self):
        for bad in ("bt0", "hci", 0):
            with self.subTest(bad=repr(bad)), self.assertRaises(ValueError):
                check_adapter(bad)



class CheckHueMapTest(unittest.TestCase):
    def test_accepts_ascending_points_and_empty(self):
        self.assertEqual(check_hue_map([[0, 358, 100], ["60", 10, 100]]), [[0.0, 358.0, 100.0], [60.0, 10.0, 100.0]])
        self.assertEqual(check_hue_map([]), [])

    def test_rejects(self):
        for bad in (
            [[0, 0, 100]],                        # one point
            [[60, 0, 100], [0, 0, 100]],          # not ascending
            [[0, 0, 100], [0, 10, 100]],          # repeated hue
            [[0, 360, 100], [60, 10, 100]],       # hue out of range
            [[0, 0, 120], [60, 10, 100]],         # saturation out of range
            [[0, 0], [60, 10, 100]],              # short point
            [["a", 0, 100], [60, 10, 100]],
            "0,0,100",
            None,
        ):
            with self.subTest(bad=repr(bad)), self.assertRaises(ValueError):
                check_hue_map(bad)


class CheckWhiteRangeTest(unittest.TestCase):
    def test_accepts_warm_below_cold(self):
        self.assertEqual(check_white_range([2000, "7000"]), [2000, 7000])

    def test_rejects(self):
        for bad in ([6500, 2700], [2700, 2700], [500, 6500], [2700, 20000], [2700], "2700,6500", None,
                    [float("inf"), 6500], [2700, float("nan")]):
            with self.subTest(bad=repr(bad)), self.assertRaises(ValueError):
                check_white_range(bad)


if __name__ == "__main__":
    unittest.main()
