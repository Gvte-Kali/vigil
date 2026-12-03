import io
import unittest
from rich.console import Console
from vigil.terminal_panels import operation_dashboard


class TerminalPanelsTest(unittest.TestCase):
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
                self.assertLessEqual(len(rendered.splitlines()), 12)

    def test_semantic_styles(self):
        from vigil.terminal_panels import value_style
        self.assertIn("yellow", value_style("Engine", "ClamAV 1.4.6 · obsolète"))
        self.assertIn("yellow", value_style("Engine silence", "103 s"))
        self.assertIn("red", value_style("Errors (target)", 2))
        self.assertIn("green", value_style("Errors (target)", 0))
        self.assertIn("cyan", value_style("Progress", "3%"))
