import io
import json
import unittest

from rich.console import Console
from vigil.render_session import event_frame, serve


class FakeLive:
    instances = []

    def __init__(self, frame, **kwargs):
        self.frames = [frame]
        self.stopped = False
        self.instances.append(self)

    def start(self, refresh=False):
        pass

    def update(self, frame, refresh=False):
        self.frames.append(frame)

    def stop(self):
        self.stopped = True


class RenderSessionTest(unittest.TestCase):
    def setUp(self):
        FakeLive.instances.clear()

    def test_workflow_heartbeat_updates_elapsed_without_step_change(self):
        from unittest.mock import patch
        output = io.StringIO()
        console = Console(file=output, width=100)
        event = json.dumps({"version": 1, "type": "workflow-start", "steps": ["Fixture"]})
        def source():
            with patch("time.monotonic", return_value=100):
                yield event
            with patch("time.monotonic", return_value=103):
                yield None
            with patch("time.monotonic", return_value=104):
                yield json.dumps({"version": 1, "type": "workflow-end", "code": 1})
            yield None
        serve(source(), console, live_factory=FakeLive)
        self.assertEqual(len(FakeLive.instances), 1)
        frames = FakeLive.instances[0].frames
        self.assertEqual(len(frames), 3)
        console.print(frames[0])
        console.print(frames[1])
        self.assertIn("00:00:00", output.getvalue())
        self.assertIn("00:00:03", output.getvalue())
        self.assertEqual(output.getvalue().count("[RUN]"), 2)

    def test_one_live_for_multiple_modules(self):
        events = [
            {"version": 1, "type": "triage", "step": "6/7", "title": "Mount",
             "language": "en", "lines": ["│ Target · /dev/sdb1"]},
            {"version": 1, "type": "activity", "title": "ClamAV", "percent": 35,
             "metrics": [["Results received", "35/100"]]},
            {"version": 1, "type": "result", "title": "Result", "rows": [["Status", "Complete"]]},
        ]
        serve(io.StringIO("".join(json.dumps(e) + "\n" for e in events)),
              Console(file=io.StringIO()), live_factory=FakeLive)
        self.assertEqual(len(FakeLive.instances), 1)
        self.assertEqual(len(FakeLive.instances[0].frames), 3)
        self.assertTrue(FakeLive.instances[0].stopped)

    def test_release_and_invalid_event(self):
        source = io.StringIO(
            '{"version":1,"type":"activity","title":"A"}\n'
            '{"version":1,"type":"release"}\n'
            '{"version":1,"type":"activity","percent":900}\n'
            '{"version":1,"type":"result","title":"B"}\n')
        output = io.StringIO()
        serve(source, Console(file=output), live_factory=FakeLive)
        self.assertEqual(len(FakeLive.instances), 2)
        self.assertTrue(all(instance.stopped for instance in FakeLive.instances))
        self.assertIn("invalid progress", output.getvalue())

    def test_findings_stay_in_frame_across_phases(self):
        events = [
            {"type": "activity", "title": "ClamAV"},
            {"type": "notice", "text": "Operator context"},
            *({"type": "notice", "text": f"/media/file{i}: Test.Signature FOUND"} for i in range(7)),
            {"type": "notice", "text": "/media/archive: Heuristics.Encrypted.Zip FOUND"},
            {"type": "result", "title": "Final result"},
        ]
        output = io.StringIO()
        console = Console(file=output, width=100)
        serve(io.StringIO("".join(json.dumps({"version": 1, **event}) + "\n" for event in events)),
              console, live_factory=FakeLive)
        self.assertNotIn(" FOUND", output.getvalue())
        console.print(FakeLive.instances[0].frames[-1])
        rendered = output.getvalue()
        self.assertLess(rendered.index("Operator context"), rendered.index("Final result"))
        self.assertIn("ClamAV", rendered)
        self.assertIn("8", rendered)
        self.assertIn("/media/file6", rendered)
        self.assertIn("/media/archive", rendered)
        self.assertNotIn("/media/file0", rendered)

    def test_shell_triage_event_is_one_json_line(self):
        import shutil
        import subprocess
        from pathlib import Path
        if not shutil.which("jq"):
            self.skipTest("jq unavailable")
        library = Path(__file__).resolve().parents[1] / "scripts/lib/vigil-render-session.sh"
        script = """
            . "$1"
            vigil_render_service_start() { :; }
            vigil_render_erase() { :; }
            vigil_render_service_send() { printf '%s\\n' "$1"; }
            vigil_render_service_triage 4/7 "Security" "$(printf 'first\\nsecond')"
        """
        completed = subprocess.run(["bash", "-c", script, "test", str(library)],
                                   capture_output=True, text=True, check=True)
        self.assertEqual(len(completed.stdout.splitlines()), 1)
        event = json.loads(completed.stdout)
        self.assertEqual(event["lines"], ["first", "second"])
        event_frame(event)

    def test_workflow_logs_are_persistent_and_unfinished_steps_not_success(self):
        events = [
            {"type": "workflow-start", "steps": ["Mount", "Inventory", "PDF"]},
            {"type": "workflow-step", "index": 1, "state": "running"},
            {"type": "workflow-output", "lines": [f"diagnostic {i:03}" for i in range(100)]},
            {"type": "workflow-step", "index": 1, "state": "ok"},
            {"type": "workflow-step", "index": 2, "state": "running"},
            {"type": "workflow-end", "code": 3},
        ]
        output = io.StringIO()
        console = Console(file=output, width=100)
        serve(io.StringIO("".join(json.dumps({"version": 1, **event}) + "\n" for event in events)),
              console, live_factory=FakeLive)
        self.assertEqual(len(FakeLive.instances), 1)
        for i in range(100):
            self.assertIn(f"diagnostic {i:03}", output.getvalue())
        console.print(FakeLive.instances[0].frames[-1])
        self.assertIn("[FAIL]", output.getvalue())
        self.assertIn("PDF", output.getvalue())

    def test_usb_wrapper_preserves_core_lock_descriptor(self):
        import os
        import subprocess
        import sys
        from unittest.mock import patch
        from vigil.device_manager import device_lease
        from vigil.usb_workflow import inherited_lease, run

        with device_lease() as fd, patch.dict(os.environ, {"VIGIL_DEVICE_LEASE": str(fd)}):
            self.assertEqual(inherited_lease(), (fd,))
            with patch("vigil.usb_workflow.sys.stdin") as stdin:
                stdin.isatty.return_value = False
                self.assertEqual(run([sys.executable, "-c",
                    "import os,fcntl; fd=int(os.environ['VIGIL_DEVICE_LEASE']); "
                    "fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)"]), 0)

    def test_long_workflow_does_not_repaint_each_log_line(self):
        events = [
            {"type": "workflow-start", "steps": ["Inventory"]},
            *({"type": "workflow-output", "lines": [f"record-{i:03}"]} for i in range(310)),
            {"type": "workflow-output", "lines": ["┌────", "│ /dev/sdb", "└────"]},
            {"type": "workflow-step", "index": 1, "state": "cancelled"},
            {"type": "workflow-end", "code": 0},
        ]
        output = io.StringIO()
        console = Console(file=output, width=32, color_system=None)
        serve(io.StringIO("".join(json.dumps({"version": 1, **event}) + "\n" for event in events)),
              console, live_factory=FakeLive)
        self.assertEqual(len(FakeLive.instances[0].frames), 3)
        for i in range(310):
            self.assertEqual(output.getvalue().count(f"record-{i:03}"), 1)
        self.assertNotIn("│ ┌", output.getvalue())
        self.assertIn("/dev/sdb", output.getvalue())
        console.print(FakeLive.instances[0].frames[-1])
        self.assertIn("[CANCEL]", output.getvalue())
        self.assertNotIn(chr(27), output.getvalue())

    def test_eof_flushes_pending_workflow_log(self):
        output = io.StringIO()
        serve(io.StringIO('{"version":1,"type":"workflow-start","steps":["Test"]}\n'
                          '{"version":1,"type":"workflow-output","lines":["last output"]}\n'),
              Console(file=output), live_factory=FakeLive)
        self.assertIn("last output", output.getvalue())
        self.assertTrue(FakeLive.instances[0].stopped)

    def test_shell_workflow_orders_logs_and_preserves_exit_code_in_pty(self):
        import os
        import shutil
        import subprocess
        import sys
        from pathlib import Path

        if not (shutil.which("script") and shutil.which("jq")):
            self.skipTest("util-linux script and jq are required")
        import shlex

        root = Path(__file__).resolve().parents[1]
        library = root / "scripts/lib/vigil-render-session.sh"
        producer = f"""
            . {shlex.quote(str(library))}
            printf 'fixture-before\n'
            (vigil_workflow_step 1 ok; vigil_workflow_step 2 running) >/dev/null
            printf 'fixture-after\n'
            vigil_workflow_step 2 failed
            exit 23
        """
        command = shlex.join([
            sys.executable, "-m", "vigil.usb_workflow", "--steps", '["First", "Second"]',
            "--", "bash", "-c", producer,
        ])
        result = subprocess.run(
            ["script", "-qec", f"stty rows 30 cols 80; exec {command}", "/dev/null"],
            text=True, capture_output=True, timeout=20, cwd=root,
            env={**os.environ, "TERM": "xterm", "NO_COLOR": "", "VIGIL_LANG": "en"},
        )
        self.assertEqual(result.returncode, 23, result.stdout + result.stderr)
        first = result.stdout.index("Logs — step 01")
        second = result.stdout.index("Logs — step 02")
        self.assertLess(first, result.stdout.index("fixture-before"))
        self.assertLess(result.stdout.index("fixture-before"), second)
        self.assertLess(second, result.stdout.index("fixture-after"))
        self.assertIn("FINAL SUMMARY", result.stdout)

    def test_plain_workflow_exit_codes_match_terminal_conventions(self):
        from unittest.mock import patch
        from vigil.usb_workflow import run

        with patch("vigil.usb_workflow.sys.stdin") as stdin:
            stdin.isatty.return_value = False
            with patch("vigil.usb_workflow.subprocess.call", side_effect=KeyboardInterrupt):
                self.assertEqual(run(["synthetic"]), 130)
            with patch("vigil.usb_workflow.subprocess.call", return_value=-15):
                self.assertEqual(run(["synthetic"]), 143)

    def test_tall_selection_remains_in_scrollback_and_keeps_prompt_visible(self):
        from unittest.mock import patch

        output = io.StringIO()
        console = Console(file=output, width=40, height=20, force_terminal=True, color_system=None)
        inventory = ["\x1eVIGIL_TRIAGE_DISK", "│ /dev/sdb"]
        inventory += [f"│ [{i}] /dev/sdb{i}" for i in range(1, 21)]
        inventory += ["\x1eVIGIL_TRIAGE_END_DISKS", "\x1eVIGIL_TRIAGE_ACTIONS", "[Q] Cancel"]
        events = [
            {"type": "workflow-start", "steps": ["Inventory"] * 10},
            *({"type": "triage", "step": "5/7", "title": "Media selection", "language": "en",
               "lines": [*inventory, f"Your choice › {answer}"]} for answer in ("", "2")),
        ]
        with patch.dict("os.environ", {"VIGIL_LANG": "en"}):
            serve(io.StringIO("".join(json.dumps({"version": 1, **event}) + "\n" for event in events)),
                  console, live_factory=FakeLive)
        self.assertEqual(output.getvalue().count("/dev/sdb20"), 1)
        frame = FakeLive.instances[0].frames[-1]
        self.assertLess(len(console.render_lines(frame)), console.height)
        console.print(frame)
        self.assertIn("Your choice › 2", output.getvalue())
        self.assertIn("[WAIT]", output.getvalue())
        self.assertIn("OVERALL PROGRESS", output.getvalue())

    def test_storage_confirmation_keeps_its_own_warning(self):
        from vigil.triage_view import triage_frame

        warning = "Work drive only · Type YES or OUI."
        for step, lines, expected in (
            ("storage-confirmation", ["│ Source · /dev/fixture", "│ " + warning], True),
            ("confirmation", ["│ Type ECRASER for the disposable destination"], False),
        ):
            output = io.StringIO()
            console = Console(file=output, width=80, color_system=None)
            console.print(triage_frame(step, "Confirm", lines, french=False, compact_prompt=True))
            self.assertEqual(warning in output.getvalue(), expected)
            if not expected:
                self.assertIn("ECRASER", output.getvalue())

    def test_selection_context_precedes_frame_and_cursor_follows_prompt(self):
        from vigil.triage_view import triage_frame
        for french in (True, False):
            with self.subTest(french=french):
                output = io.StringIO()
                console = Console(file=output, width=100, color_system=None)
                prompt = "Votre choix ›" if french else "Your choice ›"
                title = "Sélection du support" if french else "Media selection"
                context = "Entrées admissibles : 1" if french else "Eligible entries: 1"
                lines = ["\x1eVIGIL_TRIAGE_DISK", "Disk /dev/sdb",
                         "[1] /dev/sdb1", "\x1eVIGIL_TRIAGE_END_DISKS",
                         "\x1eVIGIL_TRIAGE_INFO", context,
                         "\x1eVIGIL_TRIAGE_ACTIONS", prompt]
                console.print(triage_frame("5/7", title, lines, french=french, compact_prompt=True))
                rendered = output.getvalue()
                self.assertLess(rendered.index(context), rendered.index("5/7"))
                self.assertIn(prompt + " ▌", rendered)
                self.assertEqual(rendered.count("▌"), 1)

    def test_raw_workflow_prompt_and_cancel_use_one_live(self):
        events = [
            {"type": "workflow-start", "steps": ["Source", "Destination", "Confirmation", "Copy"]},
            {"type": "triage", "step": "1/7", "title": "Source", "language": "en", "lines": []},
            {"type": "workflow-step", "index": 1, "state": "ok"},
            {"type": "workflow-step", "index": 2, "state": "running"},
            {"type": "workflow-log", "index": 2, "lines": ["Local folder", "USB partition"]},
            {"type": "workflow-prompt", "prompt": "Choice: ", "answer": "Q"},
            {"type": "workflow-end", "code": 130},
        ]
        output = io.StringIO()
        console = Console(file=output, width=100)
        serve(io.StringIO("".join(json.dumps({"version": 1, **event}) + "\n" for event in events)),
              console, live_factory=FakeLive)
        self.assertEqual(len(FakeLive.instances), 1)
        console.print(FakeLive.instances[0].frames[-2])
        self.assertIn("Choice:", output.getvalue())
        self.assertIn("[WAIT]", output.getvalue())
        console.print(FakeLive.instances[0].frames[-1])
        self.assertIn("[CANCEL]", output.getvalue())
        self.assertIn("130", output.getvalue())
        self.assertIn("USB partition", output.getvalue())

    def test_antivirus_workflow_keeps_mount_states_and_report_verdict(self):
        events = [{"type": "workflow-start", "steps": [
            "Preparation", "Detection", "Security", "Selection", "Mount",
            "Integrity", "Signatures", "ClamAV", "Additional checks",
            "Unmount", "PDF"]}]
        for index in range(1, 12):
            events.append({"type": "workflow-step", "index": index, "state": "running"})
            if index == 8:
                events.append({"type": "activity", "title": "ClamAV", "percent": 50,
                               "detail": "Scanning", "metrics": [["Results received", "5/10"]]})
            events.append({"type": "workflow-step", "index": index,
                           "state": "deferred" if index == 6 else "ok"})
        events.extend([
            {"type": "workflow-summary", "rows": [["Verdict", "Threat detected"], ["Threats", "1"]]},
            {"type": "workflow-end", "code": 0},
        ])
        output = io.StringIO()
        console = Console(file=output, width=100)
        serve(io.StringIO("".join(json.dumps({"version": 1, **event}) + "\n" for event in events)),
              console, live_factory=FakeLive)
        self.assertEqual(len(FakeLive.instances), 1)
        console.print(FakeLive.instances[0].frames[-1])
        self.assertIn("Threat detected", output.getvalue())
        self.assertIn("11/11", output.getvalue())
        self.assertIn("Unmount", output.getvalue())
        self.assertIn("PDF", output.getvalue())

    def test_antivirus_workflow_shell_syntax(self):
        import subprocess
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        for name in ("vigil_clamav_full_scan.sh", "vigil_clamav_scan.sh"):
            subprocess.run(["/usr/bin/bash", "-n", str(root / "scripts/clamav" / name)], check=True)

    def test_literal_values(self):
        frame = event_frame({"version": 1, "type": "result", "title": "Result",
                             "rows": [["Target", "[bold]name[/bold]"]]})
        output = io.StringIO()
        Console(file=output, width=80).print(frame)
        self.assertIn("[bold]name[/bold]", output.getvalue())


class SocketRenderTest(unittest.TestCase):
    def test_multiple_clients_one_session(self):
        import tempfile
        import threading
        import time
        from pathlib import Path
        from vigil.render_session import serve_socket
        from vigil.render_client import send
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "render.sock")
            output = io.StringIO()
            thread = threading.Thread(target=serve_socket,
                                      args=(path, Console(file=output, force_terminal=False)), daemon=True)
            thread.start()
            for _ in range(100):
                if Path(path).exists():
                    break
                time.sleep(.01)
            self.assertTrue(send({"type": "activity", "title": "ClamAV", "percent": 25}, path))
            self.assertTrue(send({"type": "notice", "text": "literal [test]"}, path))
            self.assertTrue(send({"type": "result", "title": "Final", "rows": [["Status", "Complete"]]}, path))
            self.assertTrue(send({"type": "close"}, path))
            thread.join(3)
            self.assertFalse(thread.is_alive())
            self.assertIn("Final", output.getvalue())
            self.assertIn("literal [test]", output.getvalue())


if __name__ == "__main__":
    unittest.main()
