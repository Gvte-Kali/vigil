import os
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class LegacyMenuTest(unittest.TestCase):
    def test_literal_device_strings_and_confirmation(self):
        script = r'''
source scripts/lib/vigil-terminal.sh
vigil_menu_heading Devices
vigil_menu_item 2 $'disk\033[31m\nother'
vigil_confirmation_panel Cloning /dev/sdb /dev/sdc "All data will be lost"
'''
        result = subprocess.run(["bash", "-c", script], cwd=ROOT, text=True,
                                capture_output=True, check=True,
                                env={**os.environ, "NO_COLOR": "1"})
        self.assertIn("[2]", result.stdout)
        self.assertNotIn(chr(27), result.stdout)
        self.assertIn("/dev/sdb", result.stdout)
        self.assertIn("/dev/sdc", result.stdout)
        self.assertIn("All data will be lost", result.stdout)

    def test_modified_scripts_parse(self):
        for path in ("scripts/lib/vigil-terminal.sh", "scripts/lib/vigil-device-triage.sh",
                     "scripts/lib/vigil-device-select.sh", "scripts/imager/vigil_disk_clone.sh",
                     "scripts/imager/vigil_disk_imager.sh", "scripts/clamav/vigil_clamav_scan.sh",
                     "scripts/clamav/vigil_clamav_full_scan.sh"):
            with self.subTest(path=path):
                subprocess.run(["bash", "-n", str(ROOT / path)], check=True)
