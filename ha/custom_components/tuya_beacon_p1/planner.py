"""Decide which adverts a turn_on sends and the state each one leaves (no Home Assistant imports, testable).

Modes are Home Assistant's colour-mode strings ("hs", "color_temp"); kwargs use Home Assistant's service keys
("brightness" 1..255, "hs_color" (hue, saturation %), "color_temp_kelvin").
"""

from __future__ import annotations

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

WARM_K, COLD_K = 2700, 6500


@dataclass(frozen=True)
class LightState:
    is_on: bool
    brightness: int
    color_mode: str          # "hs" or "color_temp"; anything else counts as white
    hs_color: tuple[float, float]
    color_temp_kelvin: int


def plan_turn_on(state: LightState, kwargs: dict) -> tuple[list[tuple[bytes, LightState]], LightState]:
    """Return [(payload, state once that payload is sent), ...] and the final state."""
    out: list[tuple[bytes, LightState]] = []
    cur = state
    if not cur.is_on:
        cur = replace(cur, is_on=True)
        out.append((onoff_payload(True), cur))
    brightness = int(kwargs.get("brightness", cur.brightness or 255))
    if "hs_color" in kwargs:
        hs = (float(kwargs["hs_color"][0]), float(kwargs["hs_color"][1]))
        cur = replace(cur, color_mode="hs", hs_color=hs, brightness=brightness)
        out.append((hsv_payload(*hs, brightness_to_percent(brightness)), cur))
    elif "color_temp_kelvin" in kwargs:
        kelvin = int(kwargs["color_temp_kelvin"])
        cur = replace(cur, color_mode="color_temp", color_temp_kelvin=kelvin)
        out.append((temp_payload(kelvin_to_temp(kelvin, WARM_K, COLD_K)), cur))
        cur = replace(cur, brightness=brightness)
        out.append((bright_payload(brightness_to_permille(brightness)), cur))
    elif "brightness" in kwargs:
        cur = replace(cur, brightness=brightness)
        if cur.color_mode == "hs":
            out.append((hsv_payload(*cur.hs_color, brightness_to_percent(brightness)), cur))
        else:
            cur = replace(cur, color_mode="color_temp")
            out.append((bright_payload(brightness_to_permille(brightness)), cur))
    if not out:   # already on, nothing to change: repeat the switch (the bulb may have missed it)
        out.append((onoff_payload(True), cur))
    return out, cur
