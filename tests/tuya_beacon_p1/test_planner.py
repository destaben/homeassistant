"""Which adverts a turn_on sends, and the state it leaves (HA-free planner used by light.py)."""

import unittest
from dataclasses import replace

from tuya_beacon_p1 import codec
from tuya_beacon_p1.planner import (
    NO_CALIBRATION,
    Calibration,
    LightState,
    correct_hs,
    plan_turn_on,
    state_from_dict,
    state_to_dict,
)

ON = codec.onoff_payload(True)


class PlanTest(unittest.TestCase):
    def test_plain_on_from_off_resends_the_white_it_should_show(self):
        # the bulb gives no feedback: it may hold another colour (a light show, a power cut, a lost frame), so a
        # switch-on sends the state Home Assistant shows, switch first so the light comes on at once
        payloads, state = plan_turn_on(LightState(False, 128, "color_temp", (0.0, 0.0), 4000), {})
        self.assertEqual(
            [p for p, _ in payloads],
            [ON, codec.temp_payload(codec.kelvin_to_temp(4000, 2700, 6500)),
             codec.bright_payload(codec.brightness_to_permille(128))],
        )
        self.assertEqual(state, LightState(True, 128, "color_temp", (0.0, 0.0), 4000))

    def test_plain_on_from_off_resends_the_colour_it_should_show(self):
        payloads, state = plan_turn_on(LightState(False, 255, "hs", (240.0, 100.0), 2700), {})
        self.assertEqual([p for p, _ in payloads], [ON, codec.hsv_payload(240, 100, 100)])
        self.assertEqual(state, LightState(True, 255, "hs", (240.0, 100.0), 2700))

    def test_plain_on_from_off_resends_the_calibrated_white(self):
        cal = Calibration(warm_k=1840, cold_k=6720)
        payloads, _ = plan_turn_on(LightState(False, 255, "color_temp", (0.0, 0.0), 6370), {}, cal)
        self.assertEqual(payloads[1][0], codec.temp_payload(codec.kelvin_to_temp(6370, 1840, 6720)))

    def test_brightness_from_off_also_resends_the_white(self):
        payloads, state = plan_turn_on(LightState(False, 255, "color_temp", (0.0, 0.0), 6500), {"brightness": 51})
        self.assertEqual(
            [p for p, _ in payloads],
            [ON, codec.temp_payload(1000), codec.bright_payload(codec.brightness_to_permille(51))],
        )
        self.assertEqual(state.brightness, 51)

    def test_plain_on_from_off_in_an_unknown_mode_resends_white(self):
        payloads, state = plan_turn_on(LightState(False, 255, "onoff", (0.0, 0.0), 2700), {})
        self.assertEqual([p for p, _ in payloads], [ON, codec.temp_payload(0), codec.bright_payload(1000)])
        self.assertEqual(state.color_mode, "color_temp")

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


LINEAR = Calibration(linearise=True)


class CorrectHsTest(unittest.TestCase):
    def test_no_calibration_sends_the_request_verbatim(self):
        self.assertEqual(correct_hs((32, 70), NO_CALIBRATION), (32.0, 70.0))

    def test_primaries_and_white_are_unchanged_by_linearising(self):
        for hs in ((0, 100), (120, 100), (240, 100)):
            h, s = correct_hs(hs, LINEAR)
            self.assertAlmostEqual(h, hs[0], places=6)
            self.assertAlmostEqual(s, 100, places=6)
        self.assertEqual(correct_hs((200, 0), LINEAR)[1], 0)

    def test_linearising_makes_a_washed_out_amber_deeper_and_redder(self):
        h, s = correct_hs((32, 70), LINEAR)
        self.assertLess(h, 32)
        self.assertGreater(s, 70)

    def test_results_stay_in_range(self):
        for cal in (LINEAR, MAPPED):
            for hs in ((-30, 50), (720, 150), (359.9, 100), (0, 0)):
                h, s = correct_hs(hs, cal)
                self.assertTrue(0 <= h < 360 and 0 <= s <= 100, (cal, hs, h, s))


MAPPED = Calibration(hue_map=((0.0, 358.0, 100.0), (60.0, 10.0, 100.0), (120.0, 112.0, 96.0), (240.0, 240.0, 68.0)))


class HueMapTest(unittest.TestCase):
    def test_a_point_is_sent_as_measured(self):
        self.assertEqual(correct_hs((120, 100), MAPPED), (112.0, 96.0))
        self.assertEqual(correct_hs((240, 100), MAPPED), (240.0, 68.0))

    def test_between_points_hue_takes_the_short_way_round(self):
        h, s = correct_hs((30, 100), MAPPED)   # halfway from 358 to 10 is 4, not 184
        self.assertAlmostEqual(h, 4.0, places=6)
        self.assertEqual(s, 100.0)

    def test_the_wrap_segment_after_the_last_point(self):
        h, s = correct_hs((300, 100), MAPPED)   # halfway from 240 (at 240) to 358 (at 360)
        self.assertAlmostEqual(h, 299.0, places=6)
        self.assertAlmostEqual(s, 84.0, places=6)

    def test_saturation_from_60_up_is_full_and_white_stays_white(self):
        self.assertEqual(correct_hs((120, 60), MAPPED)[1], 96.0)
        self.assertEqual(correct_hs((120, 0), MAPPED)[1], 0.0)
        low, mid = correct_hs((120, 20), MAPPED)[1], correct_hs((120, 40), MAPPED)[1]
        self.assertTrue(0 < low < mid < 96, (low, mid))

    def test_hue_map_wins_over_linearise(self):
        cal = Calibration(linearise=True, hue_map=MAPPED.hue_map)
        self.assertEqual(correct_hs((120, 100), cal), (112.0, 96.0))


class CalibratedPlanTest(unittest.TestCase):
    def test_colour_payload_is_corrected_but_the_state_keeps_the_request(self):
        payloads, state = plan_turn_on(LightState(True, 255, "color_temp", (0.0, 0.0), 2700), {"hs_color": (32, 70)}, LINEAR)
        self.assertEqual([p for p, _ in payloads], [codec.hsv_payload(*correct_hs((32, 70), LINEAR), 100)])
        self.assertNotEqual(payloads[0][0], codec.hsv_payload(32, 70, 100))
        self.assertEqual(state.hs_color, (32.0, 70.0))

    def test_brightness_only_in_colour_mode_resends_the_corrected_colour(self):
        payloads, _ = plan_turn_on(LightState(True, 255, "hs", (32.0, 70.0), 2700), {"brightness": 128}, LINEAR)
        self.assertEqual([p for p, _ in payloads], [codec.hsv_payload(*correct_hs((32, 70), LINEAR), 50)])

    def test_white_uses_the_calibrated_range(self):
        cal = Calibration(warm_k=2000, cold_k=7000)
        payloads, state = plan_turn_on(LightState(True, 255, "hs", (0.0, 0.0), 2700), {"color_temp_kelvin": 2000}, cal)
        self.assertEqual(payloads[0][0], codec.temp_payload(0))
        self.assertEqual(state.color_temp_kelvin, 2000)
        payloads, _ = plan_turn_on(state, {"color_temp_kelvin": 2700}, cal)
        self.assertEqual(payloads[0][0], codec.temp_payload(codec.kelvin_to_temp(2700, 2000, 7000)))



GU10_CAL = Calibration(warm_k=1840, cold_k=6720)
DEFAULT = LightState(False, 255, "color_temp", (0.0, 0.0), 6370)


class RestoreDataTest(unittest.TestCase):
    """Home Assistant drops colour attributes of an off light, so the colour/white is kept as extra restore data."""

    def test_round_trip_keeps_colour_white_and_brightness(self):
        for state in (LightState(False, 77, "hs", (240.0, 68.0), 4000), LightState(True, 200, "color_temp", (10.0, 5.0), 2700)):
            restored = state_from_dict(state_to_dict(state), DEFAULT, GU10_CAL)
            self.assertEqual(restored, replace(state, is_on=DEFAULT.is_on))   # on/off comes from the entity state

    def test_hue_360_is_kept_as_red(self):
        # Home Assistant accepts hue 0..360 inclusive; 360 is the same red as 0
        restored = state_from_dict(state_to_dict(LightState(False, 255, "hs", (360.0, 100.0), 4000)), DEFAULT, GU10_CAL)
        self.assertEqual((restored.color_mode, restored.hs_color), ("hs", (0.0, 100.0)))

    def test_missing_data_keeps_the_default(self):
        self.assertEqual(state_from_dict(None, DEFAULT, GU10_CAL), DEFAULT)
        self.assertEqual(state_from_dict({}, DEFAULT, GU10_CAL), DEFAULT)

    def test_bad_values_fall_back_field_by_field_and_kelvin_is_clamped(self):
        data = {"color_mode": "onoff", "brightness": "x", "hs_color": [400, -5], "color_temp_kelvin": 99999}
        restored = state_from_dict(data, DEFAULT, GU10_CAL)
        self.assertEqual(restored.color_mode, "color_temp")
        self.assertEqual(restored.brightness, 255)
        self.assertEqual(restored.hs_color, (0.0, 0.0))
        self.assertEqual(restored.color_temp_kelvin, 6720)

    def test_restored_white_is_what_a_plain_switch_on_resends(self):
        saved = state_to_dict(LightState(False, 252, "color_temp", (0.0, 0.0), 6370))
        payloads, _ = plan_turn_on(state_from_dict(saved, replace(DEFAULT, color_temp_kelvin=1840), GU10_CAL), {}, GU10_CAL)
        self.assertEqual(payloads[1][0], codec.temp_payload(codec.kelvin_to_temp(6370, 1840, 6720)))


if __name__ == "__main__":
    unittest.main()
