"""Colour, white and brightness payloads (DP layout of Tuya's public Beacon SDK, RGBCW light app)."""

import unittest

from tuya_beacon_p1 import codec


class PayloadTest(unittest.TestCase):
    def test_hsv_is_dp_11_with_a_two_byte_hue_and_one_byte_saturation_and_value(self):
        self.assertEqual(codec.hsv_payload(0, 100, 100), bytes.fromhex("0b000400006464"))
        self.assertEqual(codec.hsv_payload(300, 50, 1), bytes.fromhex("0b0004012c3201"))

    def test_hsv_clamps_and_wraps(self):
        self.assertEqual(codec.hsv_payload(360, 150, -3), codec.hsv_payload(0, 100, 0))
        self.assertEqual(codec.hsv_payload(-30, 10, 10), codec.hsv_payload(330, 10, 10))

    def test_white_values_are_four_byte_big_endian_dps_3_and_4(self):
        self.assertEqual(codec.bright_payload(1000), bytes.fromhex("030204000003e8"))
        self.assertEqual(codec.temp_payload(0), bytes.fromhex("04020400000000"))
        self.assertEqual(codec.bright_payload(5000), codec.bright_payload(1000))

    def test_every_payload_fits_one_frame(self):
        for p in (codec.hsv_payload(359, 100, 100), codec.bright_payload(1000), codec.temp_payload(1000)):
            self.assertLessEqual(len(p), codec.PAYLOAD_LEN)


class MappingTest(unittest.TestCase):
    def test_kelvin_maps_warm_to_0_and_cold_to_1000(self):
        self.assertEqual(codec.kelvin_to_temp(2700, 2700, 6500), 0)
        self.assertEqual(codec.kelvin_to_temp(6500, 2700, 6500), 1000)
        self.assertEqual(codec.kelvin_to_temp(9000, 2700, 6500), 1000)
        self.assertEqual(codec.kelvin_to_temp(1500, 2700, 6500), 0)

    def test_kelvin_is_linear_in_mireds_between_the_ends(self):
        # halfway between 370.4 and 153.8 mireds is 262.1 mireds = 3815 K (halfway in kelvin would be 4600 K)
        self.assertEqual(codec.kelvin_to_temp(3815, 2700, 6500), 500)
        self.assertLess(codec.kelvin_to_temp(4600, 2700, 6500), 1000)
        self.assertGreater(codec.kelvin_to_temp(4600, 2700, 6500), 500)

    def test_kelvin_follows_a_custom_white_range(self):
        self.assertEqual(codec.kelvin_to_temp(2000, 2000, 7000), 0)
        self.assertEqual(codec.kelvin_to_temp(7000, 2000, 7000), 1000)
        self.assertEqual(codec.kelvin_to_temp(2700, 2000, 7000), 363)   # (500 - 370.4) / (500 - 142.9) mireds

    def test_brightness_255_scale_to_device_scales(self):
        self.assertEqual(codec.brightness_to_percent(255), 100)
        self.assertEqual(codec.brightness_to_percent(1), 1)   # never 0: that would look off
        self.assertEqual(codec.brightness_to_permille(255), 1000)
        self.assertEqual(codec.brightness_to_permille(1), 10)   # the SDK's floor


if __name__ == "__main__":
    unittest.main()
