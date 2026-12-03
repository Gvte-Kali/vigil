"""Render a triage frame with the same Rich panel as antivirus.

The shell owns input and policy; this process only formats literal text.
"""
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rich.console import Console, Group
from rich.rule import Rule
from rich.panel import Panel
from rich.box import ROUNDED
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
    parts.extend([Rule(style="cyan"), Text(title, style="bold bright_cyan"), Text("")])
    instructions = {
        "1/7": ("Débranchez les supports à examiner, puis appuyez sur Entrée.", "Disconnect the media to examine, then press Enter."),
        "2/7": ("Branchez les supports à examiner, puis appuyez sur Entrée.", "Connect the media to examine, then press Enter."),
        "5/7": ("Saisissez le numéro du support admissible, puis validez.", "Enter the eligible device number, then confirm."),
    }
    if step in instructions:
        parts.extend([Text("ACTION ATTENDUE" if french else "ACTION REQUIRED", style="bold bright_yellow"),
                      Text(instructions[step][0 if french else 1], style="bold bright_white"), Text("")])
    info, actions = [], []
    destination = parts
    for raw in sys.stdin:
        if raw.rstrip("\r\n") == "\x1eVIGIL_TRIAGE_INFO":
            destination = info
            continue
        if raw.rstrip("\r\n") == "\x1eVIGIL_TRIAGE_ACTIONS":
            destination = actions
            continue
        line = Text.from_ansi(raw.rstrip("\r\n"))
        plain = line.plain
        if plain.startswith(("┌", "└")):
            continue
        if not plain.strip():
            continue
        if plain.startswith("│ "):
            line = line[2:]
        elif plain.startswith("│"):
            line = line[1:]
        if line.plain.strip() == title:
            continue
        if line.plain.strip().startswith("["):
            line.stylize("bold")
        if step in {"1/7", "2/7"} and ("appuyez sur Entrée" in line.plain or "press Enter" in line.plain):
            continue
        if destination is info:
            destination.append(Text(line.plain, style="grey70"))
        elif destination is actions:
            destination.append(Text(line.plain, style="bright_white"))
        else:
            destination.append(line)
    console.print(panel(("VIGIL / TRIAGE USB" if french else "VIGIL / USB TRIAGE") + " · " + step,
                        Group(*parts)))
    if info:
        console.print(Panel(Group(*info), title=Text("Informations de triage" if french else "Triage information", style="grey70"),
                            title_align="left", border_style="grey50", box=ROUNDED, padding=(0, 1)))
    for action in actions:
        console.print(action)
if __name__ == "__main__":
    main()
