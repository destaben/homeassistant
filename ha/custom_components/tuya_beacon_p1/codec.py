"""Frame builder for Tuya Beacon v1 ("P1") controller-to-device adverts.

A P1 command is one legacy advertisement (31 bytes):

    02 01 01                Flags
    09 09 <8 chars>         Complete Local Name = first 8 chars of Base64(device MAC)
    11 07 <16 bytes>        one 128-bit service UUID = XXTEA-encrypted command block

The XXTEA variant (big-endian words, 19 rounds) and the CRC-8 follow the open-source
beacon-cooked codec (MIT, https://github.com/MadeinTaly/beacon-cooked), which served as
the reference. This module only contains what sending commands needs. Pure stdlib, no
Home Assistant imports, so it can be tested on its own.
"""

from __future__ import annotations

import base64
import struct

FRAME_LEN = 31
MAX_SEQUENCE = (1 << 24) - 1
PAYLOAD_LEN = 9

CMD_DP_SET = 0x07
CMD_STATUS = 0x04          # device -> controller status/reply advert
COMPANY_ID = 0xD007        # manufacturer data key as Home Assistant reports it (bytes 07 D0 on air)
DEVICE_ADVERT_LEN = 27     # [cmd|ver][MAC 6][sequence 4][XXTEA block 16] after the company id
DP_SWITCH = 0x01
DP_TYPE_BOOL = 0x01

_MASK = 0xFFFFFFFF
_DELTA = 0x9E3779B9
_ROUNDS = 19


def crc8(data: bytes) -> int:
    """CRC-8/SMBUS: polynomial 0x07, init 0, no reflection, no final XOR."""
    value = 0
    for byte in data:
        value ^= byte
        for _ in range(8):
            value = ((value << 1) ^ 0x07) & 0xFF if value & 0x80 else (value << 1) & 0xFF
    return value


def _mix(z: int, y: int, total: int, p: int, e: int, k: tuple[int, ...]) -> int:
    return (((z >> 5 ^ y << 2) + (y >> 3 ^ z << 4)) ^ ((total ^ y) + (k[(p & 3) ^ e] ^ z))) & _MASK


def xxtea_encrypt(block: bytes, key: bytes) -> bytes:
    """Encrypt one 16-byte block with Tuya's big-endian XXTEA variant."""
    if len(block) != 16 or len(key) != 16:
        raise ValueError("block and key must each be 16 bytes")
    v = list(struct.unpack(">4I", block))
    k = struct.unpack(">4I", key)
    total = 0
    z = v[3]
    for _ in range(_ROUNDS):
        total = (total + _DELTA) & _MASK
        e = total >> 2 & 3
        for p in range(3):
            y = v[p + 1]
            v[p] = (v[p] + _mix(z, y, total, p, e, k)) & _MASK
            z = v[p]
        y = v[0]
        v[3] = (v[3] + _mix(z, y, total, 3, e, k)) & _MASK
        z = v[3]
    return struct.pack(">4I", *v)


def xxtea_decrypt(block: bytes, key: bytes) -> bytes:
    """Inverse of xxtea_encrypt."""
    if len(block) != 16 or len(key) != 16:
        raise ValueError("block and key must each be 16 bytes")
    v = list(struct.unpack(">4I", block))
    k = struct.unpack(">4I", key)
    total = (_ROUNDS * _DELTA) & _MASK
    y = v[0]
    for _ in range(_ROUNDS):
        e = total >> 2 & 3
        for p in range(3, 0, -1):
            z = v[p - 1]
            v[p] = (v[p] - _mix(z, y, total, p, e, k)) & _MASK
            y = v[p]
        z = v[3]
        v[0] = (v[0] - _mix(z, y, total, 0, e, k)) & _MASK
        y = v[0]
        total = (total - _DELTA) & _MASK
    return struct.pack(">4I", *v)


def parse_device_advert(payload: bytes, mac: bytes, key: bytes) -> tuple[int, int, bytes] | None:
    """Decode a device advert (manufacturer data after the company id).

    Returns (command, sequence, data) when the advert belongs to `mac` and decrypts with
    `key` (the decrypted block must repeat the header sequence), otherwise None. `data` is
    the 12 bytes after the sequence inside the block.
    """
    if len(payload) < DEVICE_ADVERT_LEN or payload[1:7] != mac:
        return None
    seq = int.from_bytes(payload[7:11], "big")
    plain = xxtea_decrypt(payload[11:27], key)
    if int.from_bytes(plain[:4], "big") != seq:
        return None
    return payload[0] & 0x3F, seq, plain[4:]


def sn_reply_floor(cmd: int, data: bytes) -> int | None:
    """If this is an SnReply (cmd 4, data[0] == 0), the sequence the device last accepted."""
    if cmd != CMD_STATUS or len(data) < 4 or data[0] != 0:
        return None
    return int.from_bytes(data[1:4], "big")


def mac_name(mac: bytes) -> bytes:
    """Local name a P1 device listens for: the first 8 characters of Base64(MAC)."""
    if len(mac) != 6:
        raise ValueError("MAC must be 6 bytes")
    return base64.b64encode(mac)[:8]


def parse_mac(text: str) -> bytes:
    """Parse 'AA:BB:CC:DD:EE:FF' (or without separators) into 6 bytes."""
    raw = bytes.fromhex(text.replace(":", "").replace("-", ""))
    if len(raw) != 6:
        raise ValueError("MAC must be 6 bytes")
    return raw


def build_frame(mac: bytes, cmd: int, seq: int, payload: bytes, key: bytes) -> bytes:
    """Build the 31-byte advertising data for one P1 command."""
    if len(mac) != 6:
        raise ValueError("MAC must be 6 bytes")
    if len(key) != 16:
        raise ValueError("key must be 16 bytes")
    if len(payload) > PAYLOAD_LEN:
        raise ValueError("payload must be at most 9 bytes")
    if not 0 <= seq <= MAX_SEQUENCE:
        raise ValueError("sequence must fit in 24 bits")
    if not 0 <= cmd <= 0xFF:
        raise ValueError("command must be one byte")
    plain = bytes([cmd, crc8(mac)]) + seq.to_bytes(3, "big") + payload.ljust(PAYLOAD_LEN, b"\0")
    plain += bytes([crc8(plain[1:14]), 0])
    frame = b"\x02\x01\x01" + b"\x09\x09" + mac_name(mac) + b"\x11\x07" + xxtea_encrypt(plain, key)
    assert len(frame) == FRAME_LEN
    return frame


def onoff_payload(on: bool) -> bytes:
    """DP 1 (switch), type bool, length 1."""
    return bytes([DP_SWITCH, DP_TYPE_BOOL, 1, 1 if on else 0])


# Colour, white and brightness DPs, as Tuya's public Beacon SDK RGBCW light app reads them
# (tuya-iotos-beacon-sdk-ak80x, app_bluebeacon_light_rgbcw_ak80x_pwm/app_dps.c, app_dps_download):
# DP 3 bright_value and DP 4 temp_value take the last two bytes of a 4-byte value (0..1000) and switch
# the bulb to white; DP 11 is [hue 2 bytes 0..360][saturation 0..100][value 0..100] and switches it to colour.
DP_BRIGHT = 0x03
DP_TEMP = 0x04
DP_HSV = 0x0B
DP_TYPE_RAW = 0x00
DP_TYPE_VALUE = 0x02


def _clamp(value: float, low: int, high: int) -> int:
    return max(low, min(high, int(round(value))))


def hsv_payload(hue: float, saturation: float, value: float) -> bytes:
    """DP 11: colour mode at this hue (degrees), saturation and value (percent)."""
    h = int(round(hue)) % 360
    return bytes([DP_HSV, DP_TYPE_RAW, 4, h >> 8, h & 0xFF, _clamp(saturation, 0, 100), _clamp(value, 0, 100)])


def _value_payload(dp: int, value: float) -> bytes:
    return bytes([dp, DP_TYPE_VALUE, 4]) + _clamp(value, 0, 1000).to_bytes(4, "big")


def bright_payload(permille: float) -> bytes:
    """DP 3: white brightness, 0..1000."""
    return _value_payload(DP_BRIGHT, permille)


def temp_payload(permille: float) -> bytes:
    """DP 4: white colour temperature, 0 (warm) .. 1000 (cold)."""
    return _value_payload(DP_TEMP, permille)


def kelvin_to_temp(kelvin: float, warm_k: int, cold_k: int) -> int:
    """Map a colour temperature to the DP 4 scale (warm_k -> 0, cold_k -> 1000), linear in mireds.

    DP 4 sets the mix of the warm and the cold white LEDs, and a two-LED mix moves the colour temperature
    roughly linearly in mireds (1e6 / K), not in kelvin (measured on the hallway GU10, 2026-12-21).
    """
    if kelvin <= 0:
        return 0
    warm, cold, mired = 1e6 / warm_k, 1e6 / cold_k, 1e6 / kelvin
    return _clamp((warm - mired) * 1000 / (warm - cold), 0, 1000)


def brightness_to_percent(brightness: float) -> int:
    """Home Assistant brightness (1..255) to the colour value scale, never 0 (that looks off)."""
    return _clamp(brightness * 100 / 255, 1, 100)


def brightness_to_permille(brightness: float) -> int:
    """Home Assistant brightness (1..255) to the white brightness scale; the SDK floors it at 10."""
    return _clamp(brightness * 1000 / 255, 10, 1000)
