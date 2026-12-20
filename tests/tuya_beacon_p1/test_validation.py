"""Config checks: accept valid values, reject bad ones without echoing them (they are secrets)."""

import unittest

from tuya_beacon_p1.validation import check_adapter, check_local_key, check_mac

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


if __name__ == "__main__":
    unittest.main()
