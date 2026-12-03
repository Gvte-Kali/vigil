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
