"""The monitoring dashboard (ha/dashboards/monitoring.yaml) only uses entities that its package defines.

Read as text: the CI job has no YAML library. A renamed sensor would otherwise leave an empty card with no error.
"""

from pathlib import Path
import re
import unittest

from tests.test_energy_estimates import slug

HA = Path(__file__).resolve().parent.parent / "ha"
PACKAGE = HA / "packages" / "monitoring.yaml"
DASHBOARD = HA / "dashboards" / "monitoring.yaml"


def package_entities(text: str) -> set[str]:
    rest, _, template = text.partition("\nrest:\n")[2].partition("\nautomation:\n")[0].partition("\ntemplate:\n")
    sensors, _, binary = rest.partition("\n    binary_sensor:\n")
    names = lambda block: re.findall(r'^      - name: "([^"]+)"', block, re.MULTILINE)
    return {f"sensor.{slug(n)}" for n in names(sensors) + names(template)} | {f"binary_sensor.{slug(n)}" for n in names(binary)}


class MonitoringTest(unittest.TestCase):
    def setUp(self):
        self.package = PACKAGE.read_text(encoding="utf-8")
        self.entities = package_entities(self.package)

    def references(self, text: str) -> set[str]:
        return set(re.findall(r"\b(?:binary_)?sensor\.monitor_[a-z0-9_]+", text))

    def test_the_package_defines_sensors(self):
        self.assertIn("sensor.monitor_bmax_cpu", self.entities)
        self.assertIn("binary_sensor.monitor_wan", self.entities)

    def test_dashboard_entities_exist(self):
        self.assertEqual(self.references(DASHBOARD.read_text(encoding="utf-8")) - self.entities, set())

    def test_automation_and_recorder_entities_exist(self):
        self.assertEqual(self.references(self.package) - self.entities, set())

    def test_every_sensor_can_become_unavailable(self):
        rest = self.package.partition("\nrest:\n")[2].partition("\ntemplate:\n")[0]
        for block in re.split(r"\n      - name: ", rest)[1:]:
            with self.subTest(block.splitlines()[0]):
                self.assertIn("\n        availability: ", block)
                self.assertIn("\n        unique_id: ", block)


if __name__ == "__main__":
    unittest.main()
