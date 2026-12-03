"""Render a triage frame with the same Rich panel as antivirus.

The shell owns input and policy; this process only formats literal text.
"""
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rich.console import Console, Group
from rich.text import Text
from vigil.terminal_panels import panel, workflow_overview

def main():
    step, title, columns = sys.argv[1:]
    width = max(20, min(int(columns) - 1, 100))
    console = Console(width=width, force_terminal=True,
                      color_system=None if "NO_COLOR" in os.environ else "standard")
    french = os.environ.get("VIGIL_LANG", "fr") != "en"
    overview = workflow_overview()
    parts = [overview] if overview is not None else []
    parts.append(Text(title, style="bold cyan"))
    for raw in sys.stdin:
        line = Text.from_ansi(raw.rstrip("\r\n"))
        plain = line.plain
        if not plain.strip() or plain.startswith(("┌", "└")):
            continue
        if plain.startswith("│ "):
            line = line[2:]
        elif plain.startswith("│"):
            line = line[1:]
        parts.append(line)
    console.print(panel(("VIGIL / TRIAGE USB" if french else "VIGIL / USB TRIAGE") + " · " + step,
                        Group(*parts)))
if __name__ == "__main__":
    main()
