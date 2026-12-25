"""Estimated device consumption (ha/packages/energy_estimates.yaml) stays countable in the Energy dashboard.

The Energy dashboard takes kWh sensors, so every power sensor in the package needs an integration sensor fed from
it. A source that never changes state (a constant estimate) only keeps counting with `max_sub_interval`, and
`method: left` is the right rule for step-shaped sources. Read as text: the file is plain YAML without HA tags,
but the CI job has no YAML library.
"""

from pathlib import Path
import re
import unicodedata
import unittest

PACKAGE = Path(__file__).resolve().parent.parent / "ha" / "packages" / "energy_estimates.yaml"
# Power sensors that feed other templates only and are not listed as dashboard devices.
HELPERS = {"sensor.potencia_bluetti_salida"}


def slug(name: str) -> str:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


def split_sections(text: str) -> tuple[str, str]:
    template, _, rest = text.partition("\nsensor:\n")
    return template, rest


def power_sensors(text: str) -> dict[str, str]:
    """entity_id -> block text for each template sensor."""
    template, _ = split_sections(text)
    blocks = re.split(r"\n      - name: ", template)[1:]
    out = {}
    for block in blocks:
        name = block.splitlines()[0].strip().strip('"')
        out[f"sensor.{slug(name)}"] = block
    return out


def integrations(text: str) -> list[str]:
    _, rest = split_sections(text)
    return re.split(r"\n  - platform: ", rest)[1:]


class EnergyEstimatesTest(unittest.TestCase):
    def setUp(self):
        self.text = PACKAGE.read_text(encoding="utf-8")

    def test_slug_matches_home_assistant_entity_ids(self):
        self.assertEqual(slug("Potencia estimada Pi impresora 3D"), "potencia_estimada_pi_impresora_3d")
        self.assertEqual(slug("Energía estimada lámpara"), "energia_estimada_lampara")

    def test_every_power_sensor_is_a_power_measurement_with_unique_id(self):
        for entity, block in power_sensors(self.text).items():
            with self.subTest(entity=entity):
                self.assertIn("device_class: power", block)
                self.assertIn("state_class: measurement", block)
                self.assertIn("unit_of_measurement: W", block)
                self.assertRegex(block, r"unique_id: power_\w+")

    def test_every_dashboard_power_sensor_has_an_energy_sensor(self):
        sources = [re.search(r"source: (\S+)", block).group(1) for block in integrations(self.text)]
        expected = set(power_sensors(self.text)) - HELPERS
        self.assertEqual(sorted(set(sources)), sorted(expected))
        self.assertEqual(len(sources), len(set(sources)), "one energy sensor per power sensor")

    def test_energy_sensors_keep_counting_constant_sources(self):
        for block in integrations(self.text):
            source = re.search(r"source: (\S+)", block).group(1)
            with self.subTest(source=source):
                self.assertTrue(block.startswith("integration"))
                self.assertIn("unit_prefix: k", block)
                self.assertIn("method: left", block)
                self.assertRegex(block, r"max_sub_interval:\n\s+minutes: \d+")
                self.assertRegex(block, r"unique_id: energy_\w+")

    def test_templates_reference_only_sensors_defined_here_or_external_sources(self):
        defined = set(power_sensors(self.text))
        for entity in set(re.findall(r"sensor\.potencia_[a-z0-9_]+", self.text)):
            with self.subTest(entity=entity):
                self.assertIn(entity, defined)


if __name__ == "__main__":
    unittest.main()
