"""Decide which adverts a turn_on sends and the state each one leaves (no Home Assistant imports, testable).

Modes are Home Assistant's colour-mode strings ("hs", "color_temp"); kwargs use Home Assistant's service keys
("brightness" 1..255, "hs_color" (hue, saturation %), "color_temp_kelvin").
"""

from __future__ import annotations

import colorsys
from dataclasses import dataclass, replace

from .codec import (
    bright_payload,
    brightness_to_percent,
    brightness_to_permille,
    hsv_payload,
    kelvin_to_temp,
    onoff_payload,
    temp_payload,
)

WARM_K, COLD_K = 2700, 6500   # default white range of a P1 RGBCW bulb


@dataclass(frozen=True)
class Calibration:
    """How one bulb's LEDs differ from what Home Assistant asks for. The defaults leave colours as asked;
    whites always map linearly in mireds between warm_k and cold_k (codec.kelvin_to_temp).

    Only the payload is corrected: the entity keeps showing the colour or temperature that was asked for.
    - linearise: Home Assistant's hue/saturation is gamma-encoded (sRGB), while the bulb drives its LEDs linearly
      from the HSV it gets, so mixed hues and mid saturations wash out. Linearising the RGB first undoes that.
    - hue_map: measured (requested hue, hue to send, saturation to send) points, ascending by requested hue. When set
      it replaces the linearisation: hue and full saturation are interpolated between the points (around the circle),
      and lower requested saturations are scaled down from there.
    - warm_k / cold_k: the colour temperatures DP 4 = 0 and DP 4 = 1000 really give.
    """

    linearise: bool = False
    hue_map: tuple[tuple[float, float, float], ...] = ()
    warm_k: int = WARM_K
    cold_k: int = COLD_K


NO_CALIBRATION = Calibration()

# Requested saturation from which a hue_map bulb gets the point's full saturation: the hallway Zigbee bulbs render
# 60 % as saturated as the GU10 at 100 % (measured 2026-12-21). Below it the scale follows the linearised saturation.
FULL_SATURATION = 60.0


def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _linear_saturation(sat: float) -> float:
    """Saturation (0..1) of a gamma-encoded colour at this saturation (0..100), once its RGB is linearised."""
    return 1.0 - _srgb_to_linear(1.0 - sat / 100)


def _from_hue_map(hue: float, sat: float, points: tuple[tuple[float, float, float], ...]) -> tuple[float, float]:
    n = len(points)
    for i in range(n):
        h1, out1, s1 = points[i]
        h2, out2, s2 = points[(i + 1) % n]
        if i == n - 1:
            h2 += 360
        x = hue if hue >= h1 else hue + 360
        if h1 <= x <= h2:
            t = (x - h1) / (h2 - h1) if h2 > h1 else 0.0
            break
    else:   # hue before the first point: the wrap segment from the last point
        h1, out1, s1 = points[-1]
        h2, out2, s2 = points[0]
        t = (hue + 360 - h1) / (h2 + 360 - h1)
    d_out = ((out2 - out1 + 180) % 360) - 180   # shortest way round
    out_hue = (out1 + t * d_out) % 360
    full = s1 + t * (s2 - s1)
    scale = min(1.0, _linear_saturation(sat) / _linear_saturation(FULL_SATURATION))
    return out_hue, max(0.0, min(100.0, full * scale))


def correct_hs(hs: tuple[float, float], cal: Calibration) -> tuple[float, float]:
    """The hue (degrees) and saturation (percent) to send so the bulb shows the colour Home Assistant asked for."""
    hue, sat = float(hs[0]) % 360, max(0.0, min(100.0, float(hs[1])))
    if cal.hue_map:
        return _from_hue_map(hue, sat, cal.hue_map)
    if not cal.linearise:
        return hue, sat
    rgb = tuple(_srgb_to_linear(c) for c in colorsys.hsv_to_rgb(hue / 360, sat / 100, 1.0))
    h2, s2, _ = colorsys.rgb_to_hsv(*rgb)
    return (h2 * 360 if s2 > 0 else hue), s2 * 100


@dataclass(frozen=True)
class LightState:
    is_on: bool
    brightness: int
    color_mode: str          # "hs" or "color_temp"; anything else counts as white
    hs_color: tuple[float, float]
    color_temp_kelvin: int


def state_to_dict(state: LightState) -> dict:
    """The colour, white and brightness to keep across restarts (Home Assistant drops them while a light is off)."""
    return {
        "color_mode": state.color_mode,
        "brightness": state.brightness,
        "hs_color": list(state.hs_color),
        "color_temp_kelvin": state.color_temp_kelvin,
    }


def state_from_dict(data: object, default: LightState, cal: Calibration = NO_CALIBRATION) -> LightState:
    """Read state_to_dict's output back onto `default`; a missing or bad field keeps the default's value.

    The on/off state is not part of it (it comes from the entity's own restored state). The temperature is clamped to
    the calibrated range, which may have changed since it was saved.
    """
    state = default
    if not isinstance(data, dict):
        return state
    if data.get("color_mode") in ("hs", "color_temp"):
        state = replace(state, color_mode=data["color_mode"])
    try:
        brightness = int(data.get("brightness"))
        if 1 <= brightness <= 255:
            state = replace(state, brightness=brightness)
    except (TypeError, ValueError):
        pass
    try:
        hue, sat = (float(v) for v in data.get("hs_color"))
        if 0 <= hue <= 360 and 0 <= sat <= 100:   # Home Assistant allows hue 360, the same red as 0
            state = replace(state, hs_color=(hue % 360, sat))
    except (TypeError, ValueError):
        pass
    try:
        kelvin = int(data.get("color_temp_kelvin"))
        state = replace(state, color_temp_kelvin=max(cal.warm_k, min(cal.cold_k, kelvin)))
    except (TypeError, ValueError):
        pass
    return state


def plan_turn_on(
    state: LightState, kwargs: dict, cal: Calibration = NO_CALIBRATION
) -> tuple[list[tuple[bytes, LightState]], LightState]:
    """Return [(payload, state once that payload is sent), ...] and the final state.

    Payloads carry the calibrated colour or temperature; the states keep what was asked for.
    A switch-on from off without a colour or temperature also resends the colour or white the state shows: the bulb
    gives no feedback and may hold another one (a light show, a power cut, a lost frame, the Smart Life app), and it
    comes back on in whatever it holds. The switch goes first, so the light comes on at once.
    """
    out: list[tuple[bytes, LightState]] = []
    cur = state
    if not cur.is_on and "hs_color" not in kwargs and "color_temp_kelvin" not in kwargs:
        kwargs = dict(kwargs)
        if cur.color_mode == "hs":
            kwargs["hs_color"] = cur.hs_color
        else:
            kwargs["color_temp_kelvin"] = cur.color_temp_kelvin
    if not cur.is_on:
        cur = replace(cur, is_on=True)
        out.append((onoff_payload(True), cur))
    brightness = int(kwargs.get("brightness", cur.brightness or 255))
    if "hs_color" in kwargs:
        hs = (float(kwargs["hs_color"][0]), float(kwargs["hs_color"][1]))
        cur = replace(cur, color_mode="hs", hs_color=hs, brightness=brightness)
        out.append((hsv_payload(*correct_hs(hs, cal), brightness_to_percent(brightness)), cur))
    elif "color_temp_kelvin" in kwargs:
        kelvin = int(kwargs["color_temp_kelvin"])
        cur = replace(cur, color_mode="color_temp", color_temp_kelvin=kelvin)
        out.append((temp_payload(kelvin_to_temp(kelvin, cal.warm_k, cal.cold_k)), cur))
        cur = replace(cur, brightness=brightness)
        out.append((bright_payload(brightness_to_permille(brightness)), cur))
    elif "brightness" in kwargs:
        cur = replace(cur, brightness=brightness)
        if cur.color_mode == "hs":
            out.append((hsv_payload(*correct_hs(cur.hs_color, cal), brightness_to_percent(brightness)), cur))
        else:
            cur = replace(cur, color_mode="color_temp")
            out.append((bright_payload(brightness_to_permille(brightness)), cur))
    if not out:   # already on, nothing to change: repeat the switch (the bulb may have missed it)
        out.append((onoff_payload(True), cur))
    return out, cur
