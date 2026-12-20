"""Frame builder: byte layout and pinned vectors from the reference codec."""

import struct
import unittest

from tuya_beacon_p1 import codec

# Synthetic values only: this repository is public.
MAC = bytes.fromhex("dc23509fa49a")
KEY = b"jngwRugsvwtGN00a"  # the public beacon-cooked test key, not a device key

# Produced once by beacon-cooked's reference encode() with the same inputs.
REF_ON_SEQ_123 = bytes.fromhex(
    "020101090933434e516e3653611107f7fe9c91b4b97b1bfb1209c97c4b8cf5"
)
REF_OFF_SEQ_MAX = bytes.fromhex(
    "020101090933434e516e3653611107199d993cfde6f9e69ed6ed19375e22a0"
)
REF_XXTEA_0_15 = bytes.fromhex("4dde11e96a532ba62f97ac704d71e54c")


def xxtea_decrypt(block: bytes, key: bytes) -> bytes:
    """Test-only inverse of codec.xxtea_encrypt."""
    mask, delta = 0xFFFFFFFF, 0x9E3779B9
    v = list(struct.unpack(">4I", block))
    k = struct.unpack(">4I", key)

    def mix(z, y, total, p, e):
        return (((z >> 5 ^ y << 2) + (y >> 3 ^ z << 4)) ^ ((total ^ y) + (k[(p & 3) ^ e] ^ z))) & mask

    total = 19 * delta & mask
    y = v[0]
    for _ in range(19):
        e = total >> 2 & 3
        for p in range(3, 0, -1):
            z = v[p - 1]
            v[p] = (v[p] - mix(z, y, total, p, e)) & mask
            y = v[p]
        z = v[3]
        v[0] = (v[0] - mix(z, y, total, 0, e)) & mask
        y = v[0]
        total = (total - delta) & mask
    return struct.pack(">4I", *v)


class Crc8Test(unittest.TestCase):
    def test_standard_check_value(self):
        self.assertEqual(codec.crc8(b"123456789"), 0xF4)

    def test_matches_a_real_phone_frame(self):
        # Bytes 1..13 of a decrypted Smart Life OFF command (crc8(MAC), seq 10021, DP1=0);
        # the phone put 0x95 in byte 14. Nothing here identifies the device.
        self.assertEqual(codec.crc8(bytes.fromhex("1b002725010101000000000000")), 0x95)


class XxteaTest(unittest.TestCase):
    def test_matches_reference_vector(self):
        self.assertEqual(codec.xxtea_encrypt(bytes(range(16)), KEY), REF_XXTEA_0_15)

    def test_round_trips(self):
        block = bytes(range(16))
        self.assertEqual(xxtea_decrypt(codec.xxtea_encrypt(block, KEY), KEY), block)

    def test_rejects_wrong_sizes(self):
        with self.assertRaises(ValueError):
            codec.xxtea_encrypt(bytes(15), KEY)
        with self.assertRaises(ValueError):
            codec.xxtea_encrypt(bytes(16), KEY[:15])


class BuildFrameTest(unittest.TestCase):
    def test_matches_reference_encoder(self):
        self.assertEqual(codec.build_frame(MAC, 7, 123, codec.onoff_payload(True), KEY), REF_ON_SEQ_123)
        self.assertEqual(
            codec.build_frame(MAC, 7, codec.MAX_SEQUENCE, codec.onoff_payload(False), KEY), REF_OFF_SEQ_MAX
        )

    def test_layout(self):
        frame = codec.build_frame(MAC, 7, 123, codec.onoff_payload(True), KEY)
        self.assertEqual(len(frame), 31)
        self.assertEqual(frame[:5], bytes.fromhex("0201010909"))
        self.assertEqual(frame[5:13], b"3CNQn6Sa")
        self.assertEqual(frame[13:15], bytes.fromhex("1107"))

    def test_plaintext_fields(self):
        frame = codec.build_frame(MAC, 7, 0x012345, bytes.fromhex("01010100"), KEY)
        plain = xxtea_decrypt(frame[15:], KEY)
        self.assertEqual(plain[0], 7)
        self.assertEqual(plain[1], codec.crc8(MAC))
        self.assertEqual(plain[2:5], bytes.fromhex("012345"))
        self.assertEqual(plain[5:14], bytes.fromhex("010101000000000000"))
        self.assertEqual(plain[14], codec.crc8(plain[1:14]))
        self.assertEqual(plain[15], 0)

    def test_rejects_invalid_input(self):
        payload = codec.onoff_payload(True)
        for kwargs in (
            {"key": KEY[:15]},
            {"key": KEY + b"x"},
            {"payload": bytes(10)},
            {"seq": 1 << 24},
            {"seq": -1},
            {"mac": MAC[:5]},
        ):
            args = {"mac": MAC, "cmd": 7, "seq": 1, "payload": payload, "key": KEY, **kwargs}
            with self.subTest(kwargs=list(kwargs)), self.assertRaises(ValueError):
                codec.build_frame(**args)


class HelpersTest(unittest.TestCase):
    def test_onoff_payload(self):
        self.assertEqual(codec.onoff_payload(True), bytes.fromhex("01010101"))
        self.assertEqual(codec.onoff_payload(False), bytes.fromhex("01010100"))

    def test_parse_mac(self):
        self.assertEqual(codec.parse_mac("DC:23:50:9F:A4:9A"), MAC)
        self.assertEqual(codec.parse_mac("dc23509fa49a"), MAC)
        with self.assertRaises(ValueError):
            codec.parse_mac("DC:23:50:9F:A4")


if __name__ == "__main__":
    unittest.main()
