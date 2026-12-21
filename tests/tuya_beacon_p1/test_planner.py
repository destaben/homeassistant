"""Which adverts a turn_on sends, and the state it leaves (HA-free planner used by light.py)."""

import unittest

from tuya_beacon_p1 import codec
from tuya_beacon_p1.planner import LightState, plan_turn_on

ON = codec.onoff_payload(True)


class PlanTest(unittest.TestCase):
    def test_plain_on_from_off_only_switches(self):
        payloads, state = plan_turn_on(LightState(False, 255, "color_temp", (0.0, 0.0), 2700), {})
        self.assertEqual([p for p, _ in payloads], [ON])
        self.assertTrue(state.is_on)

    def test_colour_from_off_switches_on_first_then_sets_the_colour(self):
        payloads, state = plan_turn_on(LightState(False, 128, "color_temp", (0.0, 0.0), 2700), {"hs_color": (240, 100)})
        self.assertEqual([p for p, _ in payloads], [ON, codec.hsv_payload(240, 100, codec.brightness_to_percent(128))])
        self.assertEqual((state.color_mode, state.hs_color), ("hs", (240.0, 100.0)))

    def test_white_sends_temperature_then_brightness(self):
        payloads, state = plan_turn_on(LightState(True, 255, "hs", (10.0, 50.0), 2700), {"color_temp_kelvin": 6500, "brightness": 51})
        self.assertEqual([p for p, _ in payloads], [codec.temp_payload(1000), codec.bright_payload(codec.brightness_to_permille(51))])
        self.assertEqual((state.color_mode, state.color_temp_kelvin, state.brightness), ("color_temp", 6500, 51))

    def test_brightness_only_follows_the_current_mode(self):
        hs = LightState(True, 255, "hs", (120.0, 80.0), 2700)
        self.assertEqual([p for p, _ in plan_turn_on(hs, {"brightness": 255})[0]], [codec.hsv_payload(120, 80, 100)])
        white = LightState(True, 255, "color_temp", (0.0, 0.0), 2700)
        self.assertEqual([p for p, _ in plan_turn_on(white, {"brightness": 255})[0]], [codec.bright_payload(1000)])

    def test_already_on_with_nothing_to_change_repeats_the_switch(self):
        self.assertEqual([p for p, _ in plan_turn_on(LightState(True, 255, "hs", (0.0, 0.0), 2700), {})[0]], [ON])

    def test_each_frame_carries_the_state_it_leaves(self):
        payloads, final = plan_turn_on(LightState(False, 255, "color_temp", (0.0, 0.0), 2700), {"hs_color": (30, 70)})
        after_on, after_colour = payloads[0][1], payloads[1][1]
        self.assertTrue(after_on.is_on)
        self.assertEqual(after_on.color_mode, "color_temp")   # the colour is not shown until its frame is sent
        self.assertEqual(after_colour, final)

    def test_unknown_old_mode_falls_back_to_white(self):
        payloads, _ = plan_turn_on(LightState(True, 255, "onoff", (0.0, 0.0), 2700), {"brightness": 255})
        self.assertEqual([p for p, _ in payloads], [codec.bright_payload(1000)])


if __name__ == "__main__":
    unittest.main()
