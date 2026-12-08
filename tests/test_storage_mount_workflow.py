"""Mount presentation tested with synthetic mount and privilege helpers."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("jq"), "jq unavailable")
class StorageMountWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        library = self.base / "scripts/lib"
        library.mkdir(parents=True)
        for name in ("vigil-terminal.sh", "vigil-device-triage.sh", "vigil-device-triage-ui.sh"):
            shutil.copyfile(ROOT / "scripts/lib" / name, library / name)
        self.operation = self.base / "scripts/stockage/vigil_stockage_mount.sh"
        self.operation.parent.mkdir()
        shutil.copyfile(ROOT / "scripts/stockage" / self.operation.name, self.operation)
        (library / "vigil-render-session.sh").write_text("""
            vigil_workflow_step() { printf '%s:%s\\n' "$1" "$2" >> "$EVENTS"; }
            vigil_render_service_send() { printf '%s\\n' "$1" >> "$EVENTS"; }
            vigil_render_open() { return 1; }
            vigil_render_release() { :; }
            vigil_render_service_close() { :; }
        """)
        (library / "vigil-storage-root.sh").write_text("vigil_storage_root_check() { :; }\n")
        (library / "vigil-device-ops.sh").write_text("""
            vigil_device_begin() { :; }
            sudo() {
                printf 'sudo %s\\n' "$*" >> "$CALLS"
                if [ "${2:-}" = --getro ]; then printf '0\\n'; fi
            }
            dd() { :; }
            cryptsetup() { return 1; }
            vigil_mounts_in_zone() {
                if [ "$SCENARIO" = occupied ]; then printf '/stockage/fixture\\n'; fi
            }
            run_usb_triage() { :; }
            detect_usb_devices() {
                printf 'inventory\\n' >> "$CALLS"
                DEVICE_NUM=1
                USB_DEVICES=('rawdisk|vigil-fixture|1G|Fixture|ext4|||')
                SELECTED_INDEX=0
            }
            select_device_path() { [ "$1" = /dev/vigil-fixture ]; }
            vigil_device_check() {
                printf '%s\\n' "$*" >> "$CALLS"
                [ "$1" != capture ] || printf 'fixture-identity\\n'
            }
            lsblk() {
                case "$*" in
                    *TYPE,TRAN,RM*) printf 'disk usb 1\\n' ;;
                    *FSTYPE*) printf 'ext4\\n' ;;
                    *'RO '*)
                        case "$SCENARIO" in
                            unknown) return 1 ;;
                            readonly) printf '1\\n' ;;
                            *) printf '0\\n' ;;
                        esac
                        ;;
                esac
            }
            vigil_mount_volume() {
                printf 'mount %s\\n' "$*" >> "$CALLS"
                [ "$SCENARIO" != failed ]
            }
            findmnt() { printf 'rw,nosuid,nodev,noexec\\n'; }
        """)

    def simulate(self, scenario, confirmation="YES\n", *, interactive_selection=False):
        event_log = self.base / "events"
        calls_log = self.base / "calls"
        env = {**os.environ, "VIGIL_BASE": str(self.base), "VIGIL_DATA_DIR": str(self.base / "data"),
               "VIGIL_LEGACY_CASE_DIR": str(self.base), "VIGIL_QT_STORAGE": "1",
               "VIGIL_STEP_WORKFLOW": "1", "VIGIL_ACTIVE_USER": "Alice",
               "VIGIL_LEGACY_PROJECT": "(no-project)", "VIGIL_LANG": "en", "NO_COLOR": "",
               "VIGIL_DEVICE_SELECTION": "/dev/vigil-fixture", "VIGIL_DEVICE_NONINTERACTIVE": "0",
               "SCENARIO": scenario, "EVENTS": str(event_log), "CALLS": str(calls_log)}
        if interactive_selection:
            env["VIGIL_DEVICE_SELECTION"] = ""
        event_log.write_text("")
        calls_log.write_text("")
        result = subprocess.run(["bash", str(self.operation)], env=env, input=confirmation,
                                capture_output=True, text=True, timeout=10)
        return result, event_log.read_text(), calls_log.read_text()

    def test_confirmed_mount_stays_in_storage_and_is_reported(self):
        result, events, calls = self.simulate("ok")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("6:ok", events)
        self.assertIn('["Media mounted",1]', events)
        self.assertIn("mount /stockage /dev/vigil-fixture /stockage/vigil-fixture", calls)
        self.assertNotIn("/investigation", calls)
        self.assertLess(calls.index("capture /stockage"), calls.index("mount /stockage"))

    def test_refused_confirmation_never_enables_write_or_mounts(self):
        result, events, calls = self.simulate("ok", "NO\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("5:cancelled", events)
        self.assertNotIn("mount /stockage", calls)
        self.assertNotIn("--setrw", calls)

    def test_selection_cancel_or_eof_never_accesses_selected_device(self):
        for command, inventories in (("q\n", 1), ("R\nQ\n", 2), ("", 1)):
            with self.subTest(command=command):
                result, events, calls = self.simulate("ok", command, interactive_selection=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(calls.splitlines().count("inventory"), inventories)
                self.assertIn("4:cancelled", events)
                self.assertNotIn("5:running", events)
                self.assertNotIn("capture /stockage", calls)
                self.assertNotIn("--setrw", calls)
                self.assertNotIn("mount /stockage", calls)

    def test_confirmation_eof_never_enables_write_or_mounts(self):
        result, events, calls = self.simulate("ok", "1\n", interactive_selection=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("5:waiting", events)
        self.assertIn("5:cancelled", events)
        self.assertNotIn("6:running", events)
        self.assertNotIn("--setrw", calls)
        self.assertNotIn("mount /stockage", calls)

    def test_occupied_zone_refused_before_device_access(self):
        result, events, calls = self.simulate("occupied")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("4:running", events)
        self.assertNotIn("capture /stockage", calls)
        self.assertNotIn("--setrw", calls)

    def test_unconfirmed_final_rw_is_reported_as_partial_with_error(self):
        for scenario in ("unknown", "readonly"):
            with self.subTest(scenario=scenario):
                result, events, calls = self.simulate(scenario)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("6:partial", events)
                self.assertIn('["Media mounted",1]', events)
                self.assertIn('["Errors",1]', events)
                self.assertNotIn("Read/write mount verified", result.stdout)
                self.assertNotIn("/investigation", calls)

    def test_backend_failure_never_prints_a_success_summary(self):
        result, events, _ = self.simulate("failed")
        self.assertEqual(result.returncode, 1)
        self.assertIn("6:running", events)
        self.assertNotIn("6:ok", events)
        self.assertNotIn("Script finished without errors", result.stdout)


    def test_live_reader_displays_each_typed_character_without_changing_answer(self):
        library = ROOT / "scripts/lib/vigil-device-triage-ui.sh"
        command = r'''
source "$1"
vigil_text() { printf '%s' "$2"; }
vigil_triage_render() { printf '%s\n' "$TRIAGE_INPUT_TEXT"; }
vigil_triage_read_value answer 5/7 Selection unused 64 || exit 7
printf 'ANSWER=%s\n' "$answer"
'''
        for typed, answer in (("1\n", "1"), ("R\n", "R"), ("Q\n", "Q"),
                              ("12\x7f\n", "1"), ("YES\n", "YES"),
                              ("YESx\n", "YESx"), ("1x\n", "1x")):
            with self.subTest(typed=typed):
                result = subprocess.run(["bash", "-c", command, "vigil", str(library)],
                                        input=typed, capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("Your choice › " + answer, result.stdout)
                self.assertIn("ANSWER=" + answer + "\n", result.stdout)
        for typed in ("", "YES", "YES" + "x" * 64 + "\n"):
            result = subprocess.run(["bash", "-c", command, "vigil", str(library)],
                                    input=typed, capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 7)
