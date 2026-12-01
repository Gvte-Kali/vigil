import subprocess
import tempfile
import unittest
from pathlib import Path


LIBRARY = Path(__file__).resolve().parents[1] / "scripts/lib/vigil-device-triage.sh"


class USBTriageSelectionTest(unittest.TestCase):
    def shell(self, script, *args, input=""):
        return subprocess.run(["bash", "-uc", 'source "$1"; shift; ' + script, "_", str(LIBRARY), *args],
                              input=input, text=True, capture_output=True, check=True).stdout

    def test_connection_identity_does_not_depend_on_serial(self):
        with tempfile.TemporaryDirectory() as directory:
            baseline, after = (Path(directory) / name for name in ("before", "after"))
            old = "1:2|1-1|ffff|0001|Maker|Old|duplicate\n"
            duplicate = "1:3|1-2|ffff|0001|Maker|New|duplicate\n"
            replaced = "1:4|1-1|ffff|0001|Maker|Replacement|\n"
            baseline.write_text(old)
            after.write_text(old + duplicate + replaced)
            self.assertEqual(self.shell('usb_new_devices "$1" "$2"', str(baseline), str(after)),
                             duplicate + replaced)

    def test_all_deduplicates_whole_disk_and_partitions(self):
        script = """
        vigil_text() { printf '%s' "$2"; }
        DEVICE_NUM=4
        USB_DEVICES=('whole|sdb' 'part|sdb1|1G|||||sdb' 'part|sdb2|1G|||||sdb' 'rawdisk|sdc')
        select_usb_devices
        printf '[%s]' "${SELECTED_INDICES[*]}"
        """
        self.assertTrue(self.shell(script, input="all\n").endswith("[0 3]"))
        self.assertTrue(self.shell(script, input="2,4,2\n").endswith("[1 3]"))
