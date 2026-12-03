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

    def test_legacy_colors_respect_no_color(self):
        result = subprocess.run(
            ["bash", "-c", r'. scripts/lib/vigil-terminal.sh; RED="\e[31m"; NC="\e[0m"; vigil_color_policy; printf "%bhello%b\n" "$RED" "$NC"'],
            cwd=ROOT, text=True, capture_output=True, check=True,
            env={**os.environ, "NO_COLOR": "", "TERM": "xterm"},
        )
        self.assertEqual(result.stdout, "hello\n")

    def test_legacy_clone_uses_guarded_cli_and_records_cancellation(self):
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            case = base / "data/projects/Atlas"
            case.mkdir(parents=True)
            (base / "data/active_user").write_text("Camille\x1bTest\n")
            (base / "data/active_project").write_text("Atlas\n")
            launcher = base / ".venv/bin/vigil"
            launcher.parent.mkdir(parents=True)
            launcher.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit 130\n')
            launcher.chmod(0o700)
            result = subprocess.run(
                ["bash", str(ROOT / "scripts/imager/vigil_disk_clone.sh")],
                env={**os.environ, "VIGIL_BASE": directory}, text=True, capture_output=True,
            )
            self.assertEqual(result.returncode, 130)
            self.assertEqual(result.stdout, "acquisition\nclone\n")
            log = (case / "chain_of_custody.log").read_text()
            self.assertIn("Status:start", log)
            self.assertIn("Status:cancelled", log)
            self.assertNotIn(chr(27), log)
