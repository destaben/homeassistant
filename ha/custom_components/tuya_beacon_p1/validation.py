"""Config value checks, free of Home Assistant imports so they can be unit-tested.

Error messages are fixed strings: they never contain the offending value, because the
MAC and the localKey are secrets.
"""

from __future__ import annotations

from typing import Any

from .codec import parse_mac
from .mgmt import adapter_index


def check_mac(value: Any) -> str:
    """Return the MAC in upper case, or raise ValueError without echoing it."""
    if not isinstance(value, str):
        raise ValueError("invalid MAC address")
    try:
        parse_mac(value)
    except ValueError:
        raise ValueError("invalid MAC address") from None
    return value.upper()


def check_local_key(value: Any) -> str:
    """Return the localKey, or raise ValueError without echoing it."""
    if not isinstance(value, str) or len(value) != 16 or not value.isascii():
        raise ValueError("local_key must be exactly 16 ASCII characters (quote it in secrets.yaml)")
    return value


def check_adapter(value: Any) -> str:
    """Return an 'hciN' adapter name, or raise ValueError."""
    if not isinstance(value, str):
        raise ValueError("invalid adapter name")
    adapter_index(value)
    return value


def check_hue_map(value: Any) -> list[list[float]]:
    """Return [[requested hue, hue to send, saturation to send], ...]: two or more points, ascending requested hues."""
    message = "hue_map must be a list of [requested hue, hue to send, saturation to send] points"
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        raise ValueError(message)
    if not value:
        return []
    points = []
    for point in value:
        if isinstance(point, (str, bytes)) or not isinstance(point, (list, tuple)) or len(point) != 3:
            raise ValueError(message)
        try:
            h_in, h_out, s_out = (float(v) for v in point)
        except (TypeError, ValueError):
            raise ValueError(message) from None
        if not (0 <= h_in < 360 and 0 <= h_out < 360 and 0 <= s_out <= 100):
            raise ValueError("hue_map hues must be 0..359 and saturations 0..100")
        points.append([h_in, h_out, s_out])
    if len(points) < 2 or any(b[0] <= a[0] for a, b in zip(points, points[1:])):
        raise ValueError("hue_map needs two or more points in ascending requested hue")
    return points


def check_white_range(value: Any) -> list[int]:
    """Return [warm, cold] kelvin, 1000 <= warm < cold <= 10000."""
    try:
        warm, cold = (int(v) for v in value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("white_range_kelvin must be [warm, cold] in kelvin") from None
    if isinstance(value, (str, bytes)) or not 1000 <= warm < cold <= 10000:
        raise ValueError("white_range_kelvin must be [warm, cold] with 1000 <= warm < cold <= 10000")
    return [warm, cold]
