from pathlib import Path
import re
import unittest


class EventsToHypiumConfigTests(unittest.TestCase):
    def test_generated_hapray_config_uses_phone_device_label(self):
        source = Path("scripts/events_to_hypium.py").read_text(encoding="utf-8")
        match = re.search(r'"label":\s*"([^"]+)"', source)

        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "phone")


if __name__ == "__main__":
    unittest.main()
