import io
import unittest
from rich.console import Console
from vigil.terminal_panels import operation_dashboard


class TerminalPanelsTest(unittest.TestCase):
    def test_standard_progress_bar_measured_only(self):
        from rich.text import Text
        from vigil.terminal_panels import ThickProgressBar, transfer_dashboard
        for width in (32, 80, 120):
            for percent in (0, 50, 100):
                output = io.StringIO()
                Console(file=output, width=width, force_terminal=True, color_system="standard").print(ThickProgressBar(percent))
                plain = Text.from_ansi(output.getvalue()).plain.strip()
                self.assertEqual(len(plain), width)
                self.assertEqual(plain.count("█"), int(width * percent / 100))
                self.assertEqual(plain.count("░"), width - int(width * percent / 100))
                self.assertIn("\x1b[92m", output.getvalue())
        for percent in (None, 50):
            output = io.StringIO()
            Console(file=output, width=80).print(operation_dashboard(
                "Fixture", [], [], (percent, "Working", [])))
            self.assertEqual("█" in output.getvalue(), percent is not None)
        output = io.StringIO()
        Console(file=output, width=80).print(transfer_dashboard(
            "RAW", "Copy", 100, str, lambda: 10)((50,), 5, ".", 50, ""))
        self.assertIn("████", output.getvalue())

    def test_antivirus_information_above_progress(self):
        from unittest.mock import Mock
        from time import monotonic
        from vigil.terminal_panels import scan_dashboard
        stream = io.StringIO()
        Console(file=stream, width=100).print(scan_dashboard(
            (5, 0, 0, 0, monotonic(), "fixture"), 5, "...", 50, "",
            total=10, offset=0, expected=10, target_index=1, target_count=1,
            elapsed_offset=0, rate=Mock(rate=Mock(return_value=1)),
            context=[("Engine", "ClamAV fixture"), ("Signatures", "fixture signatures")],
            events=[]))
        rendered = stream.getvalue()
        self.assertLess(rendered.index("fixture signatures"), rendered.index("VIGIL / CLAMAV"))
        self.assertIn("████", rendered)

    def test_literal_values_and_narrow_width(self):
        for width in (40, 48, 80, 120):
            stream = io.StringIO()
            console = Console(file=stream, width=width, force_terminal=False)
            console.print(operation_dashboard("VIGIL", [("Target", "[bold]name[/bold]")],
                         [("Results", "12/24")], (50, "Scanning...", [("ETA", "Unknown")]),
                         ["[ALERT] fixture"]))
            text = stream.getvalue()
            self.assertIn("[bold]name[/bold]", text)
            self.assertIn("12/24", text)
            self.assertIn("Scanning...", text)
            self.assertTrue(all(len(line) <= width for line in text.splitlines()))

    def test_localized_compact_workflow(self):
        from unittest.mock import patch
        import os
        for language, phase, label in (("fr", "[2/5] Analyse ClamAV", "Résultats reçus"),
                                       ("en", "[2/5] ClamAV analysis", "Results received")):
            with patch.dict(os.environ, {"VIGIL_LANG": language, "VIGIL_WORKFLOW_PHASE": phase}):
                stream = io.StringIO()
                Console(file=stream, width=100, force_terminal=False).print(
                    operation_dashboard("VIGIL", [("Operator", "Analyst")],
                        [("Results received", "12/24")], (50, "Working", [("ETA", "—")])))
                rendered = stream.getvalue()
                self.assertIn(phase, rendered)
                self.assertIn(label, rendered)
                self.assertIn("[5] PDF", rendered)
                self.assertLessEqual(len(rendered.splitlines()), 14)
                self.assertLess(rendered.index(label), rendered.index("Analyst"))

    def test_semantic_styles(self):
        from vigil.terminal_panels import value_style
        self.assertIn("yellow", value_style("Engine", "ClamAV 1.4.6 · obsolète"))
        self.assertIn("yellow", value_style("Engine silence", "103 s"))
        self.assertIn("red", value_style("Errors (target)", 2))
        self.assertIn("green", value_style("Errors (target)", 0))
        self.assertIn("cyan", value_style("Progress", "3%"))

    def test_triage_groups_disks_and_preserves_selection_indices(self):
        import subprocess
        import os
        import sys
        from pathlib import Path
        from rich.text import Text
        root = Path(__file__).resolve().parents[1]
        fixture = "\n".join([
            "\x1eVIGIL_TRIAGE_DISK", "│ Disque · /dev/sdb",
            "│ Capacité / modèle · 29,3G · PHILIPS",
            "\x1eVIGIL_TRIAGE_ENTRY", "│ [2] /dev/sdb1", "│ [RO] Accès bloc",
            "\x1eVIGIL_TRIAGE_DISK", "│ Disque · /dev/sdc",
            "\x1eVIGIL_TRIAGE_ENTRY", "│ [1] /dev/sdc1",
            "\x1eVIGIL_TRIAGE_END_DISKS",
            "\x1eVIGIL_TRIAGE_INFO", "│ Alertes HID · 0",
            "\x1eVIGIL_TRIAGE_ACTIONS", "[all] Tout sélectionner",
        ])
        result = subprocess.run(
            [sys.executable, str(root / "vigil/triage_view.py"), "5/7", "Sélection du support", "100"],
            input=fixture, capture_output=True, text=True, check=True,
            env={**os.environ, "VIGIL_LANG": "fr"})
        output = Text.from_ansi(result.stdout).plain
        self.assertIn("Disque · /dev/sdb", output)
        self.assertIn("Disque · /dev/sdc", output)
        self.assertIn("[2]  /dev/sdb1", output)
        self.assertIn("[1]  /dev/sdc1", output)
        self.assertLess(output.index("/dev/sdb1"), output.index("Disque · /dev/sdc"))
        self.assertLess(output.index("/dev/sdc1"), output.index("Informations de triage"))
        self.assertLess(output.index("Informations de triage"), output.index("[all]"))
        self.assertNotIn("VIGIL_TRIAGE_DISK", output)

    def test_common_frame_order_and_literal_actions(self):
        from rich.text import Text
        from vigil.terminal_panels import operation_frame
        for width in (40, 80, 120):
            stream = io.StringIO()
            Console(file=stream, width=width, force_terminal=False).print(
                operation_frame("VIGIL", Text("Active operation"),
                                information=[("Context", Text("[literal] device"))],
                                actions=["[Q] Cancel"]))
            output = stream.getvalue()
            self.assertLess(output.index("Active operation"), output.index("Context"))
            self.assertLess(output.index("[literal] device"), output.index("[Q] Cancel"))
            self.assertTrue(all(len(line) <= width for line in output.splitlines()))

    def test_transfer_animation_does_not_move_metrics(self):
        from unittest.mock import patch
        from vigil.terminal_panels import transfer_dashboard
        def size(value):
            return f"{value:.1f} MiB"
        for language, status in (("fr", "Statut"), ("en", "Status")):
            with patch.dict("os.environ", {"VIGIL_LANG": language, "VIGIL_WORKFLOW_PHASE": ""}):
                dashboard = transfer_dashboard("VIGIL / COPY", "Copy", 100, size, lambda: 10)
                frames = []
                for dots in (".", "..", "..."):
                    stream = io.StringIO()
                    Console(file=stream, width=80).print(dashboard((50,), 5, dots, 50, ""))
                    frames.append(stream.getvalue().splitlines())
                self.assertIn(status, frames[0][1])
                self.assertIn("Copy...", frames[2][1])
                self.assertEqual(frames[0][2:], frames[1][2:])
                self.assertEqual(frames[1][2:], frames[2][2:])

    def test_quiet_success_only_suppresses_completed_live_message(self):
        from unittest.mock import Mock
        from vigil.progress import LiveActivity
        for status in ("Completed", "Failed", "Partial", "Cancelled"):
            activity = LiveActivity("Copy", stream=io.StringIO(), tty=True,
                                    embedded=False, quiet_success=True)
            activity.started = activity.clock()
            activity.live = Mock()
            activity.message = Mock()
            activity.outcome(status)
            activity.__exit__(None, None, None)
            self.assertEqual(activity.message.called, status != "Completed")

    def test_transfer_context_stays_visible(self):
        from vigil.terminal_panels import transfer_dashboard
        dashboard = transfer_dashboard("VIGIL / COPY", "Copy", 100, str, lambda: 10,
                                      context=lambda: [("Source", "/dev/sdb"), ("Destination", "/dev/sdc"), ("Phase", "1/3")])
        output = io.StringIO()
        Console(file=output, width=80).print(dashboard((50,), 5, "...", 50, ""))
        rendered = output.getvalue()
        self.assertIn("/dev/sdb", rendered)
        self.assertIn("/dev/sdc", rendered)
        self.assertIn("1/3", rendered)
        self.assertIn("50.0%", rendered)
