import subprocess
import tempfile
import unittest
from pathlib import Path


LIBRARY = Path(__file__).resolve().parents[1] / "scripts/lib/vigil-device-triage.sh"


class USBTriageSelectionTest(unittest.TestCase):
    def shell(self, script, *args, input=""):
        return subprocess.run(["bash", "-uc", 'source "${1%/*}/vigil-terminal.sh"; source "$1"; shift; ' + script, "_", str(LIBRARY), *args],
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

    def test_grouped_render_keeps_original_indexes_and_wraps_special_labels(self):
        import re
        import unicodedata

        rows = [
            "part|sdb1|4G|Disk|ext4|Volume A|Linux|sdb",
            "whole|sdb|8G|Disk|2",
            "part|sdc1|4G|Disk|ntfs|Archive B|Data|sdc",
            "part|sdb2|4G|Disk|ext4|Données 新新新新新新 très longues \\ [!]\x07\u202e|Data|sdb",
        ]
        for count, expected in ((1, [1]), (2, [1, 2]), (4, [1, 2, 4, 3])):
            with self.subTest(count=count):
                result = self.shell('''
                    COLUMNS=32
                    VIGIL_LANG=en
                    USB_DEVICES=("$@")
                    DEVICE_NUM=$#
                    declare -A PARENT_SIZE=([sdb]=8G [sdc]=4G)
                    declare -A PARENT_MODEL=([sdb]='Fixture A' [sdc]='Fixture B')
                    declare -A DEVICE_ACCESS=([sdb]=RO [sdb1]=RO [sdb2]=RO [sdc1]=RW)
                    display_usb_devices
                    select_usb_device 'to select'
                    printf '\\nINDEX=%s\\n' "$SELECTED_INDEX"
                ''', *rows[:count], input=f"{count}\n")
                inventory, selection = result.split("Selection · to select", 1)
                self.assertEqual(list(map(int, re.findall(r"│ \[(\d+)\] ", inventory))), expected)
                self.assertIn(f"INDEX={count - 1}", selection)
                self.assertNotIn(chr(7), result)
                self.assertNotIn("\u202e", result)
                self.assertNotIn("\ufffd", result)
                if count == 4:
                    self.assertIn("Données", result)
                    self.assertIn("[RW]", result)
                    self.assertIn("[RO]", result)
                    self.assertEqual(result.count("新"), 6)
                for line in result.splitlines():
                    columns = sum(2 if unicodedata.east_asian_width(c) in {"W", "F"} else 1 for c in line)
                    self.assertLessEqual(columns, 32, line)

    def test_mounted_selector_keeps_machine_output_separate(self):
        bridge = LIBRARY.with_name("vigil-device-select.sh")
        result = subprocess.run(["bash", str(bridge), "--mounted", "/investigation/a", "/investigation/b"],
                                input="2\n", text=True, capture_output=True, check=True)
        self.assertEqual(result.stdout, "1\n")
        self.assertRegex(result.stderr, r"\[2\]\s+(?:·\s+)?/investigation/b(?:\s|$)")

    def test_triage_stage_headers_and_machine_output(self):
        result = self.shell('VIGIL_LANG=fr; VIGIL_WORKFLOW_PHASE="[1/5] Triage"; vigil_triage_render 3/7 "Détection USB" vigil_triage_wait_panel 4 10')
        self.assertIn("3/7", result)
        self.assertIn("[1/5] Triage", result)
        self.assertIn("4 / 10 s", result)
        self.assertNotIn(chr(27), result)

    def test_live_frames_use_terminal_input_size(self):
        import os
        import pty
        import fcntl
        import termios
        import struct
        import errno
        import importlib.util
        if importlib.util.find_spec("rich") is None:
            self.skipTest("rich unavailable")
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 100, 0, 0))
        script = 'source "${1%/*}/vigil-terminal.sh"; source "$1"; vigil_triage_render 3/7 Detection vigil_triage_wait_panel 0 10; vigil_triage_render 3/7 Detection vigil_triage_wait_panel 1 10; vigil_triage_release; vigil_render_service_close'
        with subprocess.Popen(["bash", "-c", script, "_", str(LIBRARY)], stdin=slave, stdout=slave, stderr=slave,
                              env={**os.environ, "TERM": "xterm", "VIGIL_EMBEDDED_TERMINAL": "0", "VIGIL_SCAN_VERBOSE": "0"}) as child:
            os.close(slave)
            chunks = []
            try:
                while True:
                    try:
                        chunk = os.read(master, 8192)
                    except OSError as exc:
                        if exc.errno != errno.EIO:
                            raise
                        break
                    if not chunk:
                        break
                    chunks.append(chunk)
                self.assertEqual(child.wait(timeout=10), 0)
            finally:
                os.close(master)
        output = b"".join(chunks).decode()
        self.assertRegex(output, r"\x1b\[\d+A")
        self.assertIn("╮", output)
        self.assertIn("╯", output)

    def test_pipeline_updates_use_original_terminal(self):
        import os
        import pty
        import fcntl
        import termios
        import struct
        import errno
        import importlib.util
        if importlib.util.find_spec("rich") is None:
            self.skipTest("rich unavailable")
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 100, 0, 0))
        script = '''
            source "${1%/*}/vigil-terminal.sh"; source "$1"
            vigil_text() { printf '%s' "$2"; }
            mount_events=()
            mount_stage_panel() { printf '%s\n' "${mount_events[@]}"; }
            vigil_triage_render 6/7 Mount mount_stage_panel
            shopt -s lastpipe; set +m
            printf 'one\ntwo\n' | vigil_triage_mount_stream "$2"
            vigil_triage_render 7/7 Result mount_stage_panel
            vigil_triage_release; vigil_render_service_close
        '''
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "mount.log"
            with subprocess.Popen(["bash", "-c", script, "_", str(LIBRARY), str(log)],
                                  stdin=slave, stdout=slave, stderr=slave,
                                  env={**os.environ, "TERM": "xterm", "VIGIL_EMBEDDED_TERMINAL": "0", "VIGIL_SCAN_VERBOSE": "0"}) as child:
                os.close(slave)
                chunks = []
                try:
                    while True:
                        try:
                            chunk = os.read(master, 8192)
                        except OSError as exc:
                            if exc.errno != errno.EIO:
                                raise
                            break
                        if not chunk:
                            break
                        chunks.append(chunk)
                    self.assertEqual(child.wait(timeout=10), 0)
                finally:
                    os.close(master)
            self.assertEqual(log.read_text(), "one\ntwo\n")
        output = b"".join(chunks).decode()
        self.assertNotIn("┌", output)
        self.assertIn("╮", output)
        self.assertGreaterEqual(len(__import__("re").findall(r"\x1b\[\d+A", output)), 2)
