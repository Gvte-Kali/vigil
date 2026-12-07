"""Registry and real pseudo-terminal coverage for the interactive DFIR shell."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.document import Document
from typer.main import get_command
from typer.testing import CliRunner

from vigil import cli, storage
from vigil.interactive_shell import ContextCompleter, Shell, ShellHistory, case_arguments, lookup

HAVE_PTY = all(importlib.util.find_spec(name) for name in ("pexpect", "pyte"))


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.root = get_command(cli.app)

    def test_context_args_keep_explicit_case_and_write_confirmation(self):
        case = "a" * 32
        other = "b" * 32
        _, command, _ = lookup(self.root, ["evidence", "add"])
        self.assertEqual(case_arguments(command, ["--operator", "A", "/source"], case),
                         ["--operator", "A", case, "/source"])
        self.assertEqual(case_arguments(command, [other, "/source"], case), [other, "/source"])
        self.assertEqual(case_arguments(command, [other], case), [other])
        with patch("vigil.cli.device_manager.operate", side_effect=ValueError("confirm writes")) as operate:
            result = CliRunner().invoke(cli.app, ["--json", "devices", "mount", "--zone", "storage", "--device", "/dev/sdz"])
        self.assertEqual(result.exit_code, 1)
        self.assertIs(operate.call_args.kwargs["confirm_write"], False)

    def test_completion_registry_and_sensitive_history(self):
        shell = SimpleNamespace(root=self.root, context=(), operator="Case Analyst",
                                cases=[{"id": "abc", "name": "Case Alpha"}],
                                case_id="abc", modules=["vigil.census"],
                                devices=["/dev/sdz"], mounts=[])
        shell.resolve = lambda words: lookup(self.root, words)
        completer = ContextCompleter(shell)
        def candidates(command):
            return {item.text for item in completer.get_completions(Document(command), CompleteEvent())}
        self.assertIn("case-scan", candidates("antivirus ca"))
        self.assertEqual(candidates("reports set-language "), {"fr", "en", "auto"})
        self.assertEqual(candidates("antivirus case-scan --report-language "), {"fr", "en"})
        self.assertIn("deep", candidates("antivirus case-scan --profile d"))
        self.assertIn("record", candidates("devices integrity r"))
        self.assertIn("fast", candidates("devices mount --integrity f"))
        self.assertIn("/dev/sdz", candidates("devices mount --device /dev/s"))
        self.assertIn("abc", candidates("evidence list a"))
        self.assertIn("vigil.census", candidates("analysis run v"))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "blue report.pdf")
            path.touch()
            self.assertIn(f"'{path}'", candidates(f"reports delete-antivirus {temp}/blue"))
        history = ShellHistory(self.root)
        for command in ("devices status", "operator Case Analyst", "use abc", "evidence add /protected/file"):
            history.append_string(command)
        self.assertEqual(history.get_strings(), ["devices status"])

    def test_supervision_distinguishes_empty_failed_stale_unknown(self):
        shell = SimpleNamespace(sample_time=time.monotonic(), mounts=[])
        self.assertEqual(Shell.zone(shell, "/investigation"), ("0", "not applicable"))
        shell.mounts = [{"zone": "/investigation", "verified": True}]
        self.assertEqual(Shell.zone(shell, "/investigation"), ("1", "verified"))
        shell.mounts[0]["verified"] = False
        self.assertEqual(Shell.zone(shell, "/investigation"), ("1", "failed"))
        shell.sample_time -= 60
        self.assertEqual(Shell.zone(shell, "/investigation"), ("?", "stale"))
        shell.mounts = None
        self.assertEqual(Shell.zone(shell, "/investigation"), ("?", "unknown"))

    def test_analysis_uses_case_adapter_and_live_device_manager(self):
        runner = CliRunner()
        with patch("vigil.adapters.analysis_command", return_value=["approved-adapter"]) as adapter, \
                patch("vigil.cli.device_manager.run_job", return_value=2) as job:
            result = runner.invoke(cli.app, ["antivirus", "case-scan", "case", "--operator", "Analyst", "--profile", "deep"])
        self.assertEqual(result.exit_code, 2)
        self.assertEqual(adapter.call_args.args[1:], ("case", "Analyst", "vigil.clamav"))
        self.assertEqual(adapter.call_args.kwargs["profile"], "deep")
        job.assert_called_once_with(["approved-adapter"], analysis=True)

    @unittest.skipUnless(HAVE_PTY, "pexpect and pyte are required")
    def test_bare_entry_point_shows_help_in_real_terminal(self):
        import pexpect

        with pexpect.spawn(sys.executable, ["-m", "vigil.cli"], dimensions=(24, 80),
                           encoding="utf-8", timeout=10,
                           env={**os.environ, "TERM": "xterm", "NO_COLOR": ""}) as process:
            process.expect("Usage: vigil")
            process.expect(pexpect.EOF)
            self.assertNotIn("Interactive DFIR Shell", process.before)
            process.close()
            self.assertEqual(process.exitstatus, 0)

    def test_no_terminal_help_json_and_root_guard(self):
        process = subprocess.run([sys.executable, "-m", "vigil.cli"], stdin=subprocess.DEVNULL,
                                 capture_output=True, text=True, check=True, timeout=15)
        self.assertIn("Usage: vigil", process.stdout)
        self.assertNotIn("Interactive DFIR Shell", process.stdout)
        runner = CliRunner()
        with patch("vigil.cli.os.geteuid", return_value=0):
            result = runner.invoke(cli.app, ["shell"])
        self.assertEqual(result.exit_code, 1)
        self.assertIn("unprivileged", result.output)
        result = runner.invoke(cli.app, ["--json", "system", "status"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("mounts", json.loads(result.stdout))


@unittest.skipUnless(HAVE_PTY and os.getuid() != 0, "requires pexpect, pyte and an unprivileged user")
class ShellPTYTest(unittest.TestCase):
    def test_navigation_completion_context_and_fixed_header(self):
        for width in (92, 48):
            with self.subTest(width=width), tempfile.TemporaryDirectory() as temp:
                self.exercise(width, temp)

    def exercise(self, width, temp):
        import pexpect
        import pyte

        state = Path(temp) / "cases.sqlite"
        with storage.database(state) as connection:
            case = storage.create_case(connection, "Atlas", "Case Analyst", reference="TEST-26")
        env = {**os.environ, "TERM": "xterm-256color", "NO_COLOR": "",
               "PROMPT_TOOLKIT_NO_CPR": "1", "VIGIL_STATE_DIR": temp}
        sensor = Path(temp) / "mount-state"
        sensor.write_text("empty")
        boot = """
import os
from pathlib import Path
from vigil import cli, interactive_shell
interactive_shell.REFRESH_SECONDS = .2
def observe():
    state = Path(os.environ["VIGIL_TEST_MOUNT_STATE"]).read_text()
    if state == "error":
        raise OSError("test mount read error")
    if state == "empty":
        return []
    return [{"zone": "/investigation", "mountpoint": "/investigation/test",
             "path": "/dev/sdz", "mount_mode": "ro", "verified": state == "verified"}]
interactive_shell.device_manager.status = observe
cli.main()
"""
        env["VIGIL_TEST_MOUNT_STATE"] = str(sensor)
        argv = ["-c", boot, "shell", "--db", str(state)] if width > 50 else ["-m", "vigil.cli", "shell"]
        process = pexpect.spawn(sys.executable, argv, env=env, encoding="utf-8", dimensions=(26, width))
        self.addCleanup(process.close, force=True)
        screen = pyte.Screen(width, 26)
        decoder = pyte.Stream(screen)

        def until(predicate):
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                try:
                    decoder.feed(process.read_nonblocking(65536, timeout=0.15))
                except pexpect.TIMEOUT:
                    pass
                if predicate(screen.display):
                    return
            self.fail("\n".join(screen.display))

        def find(text):
            until(lambda display: any(text in row for row in display))

        def send(command, text):
            process.sendline(command)
            find(text)

        find("vigil [root]")
        find("Investigation 0 RO")
        if width > 50:
            process.send("antiv")
            sensor.write_text("verified")
            find("Investigation 1 RO [+] verified")
            sensor.write_text("failed")
            find("Investigation 1 RO [!] failed")
            sensor.write_text("error")
            find("Mount check failed")
            sensor.write_text("empty")
            find("Investigation 0 RO")
            process.sendcontrol("c")
            find("^C")
        process.send("antiv")
        find("antivirus")
        until(lambda rows: any("Manage ClamAV" in row or "Manage Cl" in row for row in rows))
        process.send("\t")
        find("> antivirus")
        process.sendline("")
        find("vigil [antivirus]")
        send("yara", "vigil [antivirus/yara]")
        send("help", "Use COMMAND -h for details.")
        send("home", "vigil [root]")
        if width > 50:
            send('operator "Case Analyst"', "Operator: Case Analyst")
            send(f"use {case}", "TEST-26")
            send("evidence list", "No registered evidence")
            send("--json devices status", '{"mounts":')
        send("!touch /tmp/vigil-shell-not-a-command", "Unknown Vigil command")
        send("tree", "antivirus")
        until(lambda rows: "VIGIL" in rows[0] and "Investigation" in rows[1])
        process.sendcontrol("c")
        find("^C")
        process.sendcontrol("d")
        process.expect(pexpect.EOF, timeout=10)
        process.close()
        self.assertEqual(process.exitstatus, 0)
