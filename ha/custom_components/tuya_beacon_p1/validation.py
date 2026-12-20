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
