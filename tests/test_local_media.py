"""Sounds played on the speakers come from this Home Assistant, never from the internet.

The alarm siren and the arm/disarm chimes must play during an internet outage, and an
outside host must not learn when the alarm fires. Media files live in `ha/media/sounds/`
(untracked) and are played as `media-source://media_source/local/...`.

Scope: the values of `media_content_id` and `media_file` keys, read as text. A URL built by a
template at run time is not seen; notification links and images are not media played aloud.
"""

from pathlib import Path
import re
import unittest

HA = Path(__file__).resolve().parent.parent / "ha"
FILES = ("automations.yaml", "scripts.yaml")
MEDIA_ID = re.compile(
    r"^\s*(?:- )?(?:media_content_id|media_file):\s*['\"]?(?P<value>[^'\"\s#]+)", re.MULTILINE
)


def media_ids(text: str) -> list[str]:
    return [m.group("value") for m in MEDIA_ID.finditer(text)]


class LocalMediaTest(unittest.TestCase):
    def test_parser_reads_quoted_and_plain_values(self):
        text = (
            "      media_content_id: https://example.invalid/a.mp3\n"
            "      media_content_id: 'media-source://media_source/local/b.mp3'\n"
            "    - media_file: HTTP://example.invalid/c.mp3\n"
        )
        self.assertEqual(
            media_ids(text),
            [
                "https://example.invalid/a.mp3",
                "media-source://media_source/local/b.mp3",
                "HTTP://example.invalid/c.mp3",
            ],
        )

    def test_no_media_is_fetched_from_the_internet(self):
        for name in FILES:
            for value in media_ids((HA / name).read_text(encoding="utf-8")):
                with self.subTest(file=name, media=value):
                    self.assertNotRegex(value, r"(?i)^https?://")

    def test_alarm_sounds_are_local(self):
        ids = media_ids((HA / "automations.yaml").read_text(encoding="utf-8"))
        for sound in ("alarm_armed.mp3", "alarm_disarmed.mp3", "alarm_siren.mp3"):
            with self.subTest(sound=sound):
                self.assertIn(f"media-source://media_source/local/sounds/{sound}", ids)


if __name__ == "__main__":
    unittest.main()
