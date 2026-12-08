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
from vigil.terminal_panels import operation_frame, workflow_overview

def triage_frame(step, title, lines, *, french, compact_prompt=False, prompt_only=False):
    """Build a renderable without owning a terminal or starting Live."""
    overview = workflow_overview()
    parts = [overview] if overview is not None else []
    if step not in {"confirmation", "storage-confirmation", "destination"}:
        parts.append(Text(title, style="bold bright_cyan"))
    instructions = {
        "1/7": ("Débranchez les supports à examiner, puis appuyez sur Entrée.", "Disconnect the media to examine, then press Enter."),
        "2/7": ("Branchez les supports à examiner, puis appuyez sur Entrée.", "Connect the media to examine, then press Enter."),
        "storage-confirmation": ("Support de travail uniquement · Saisissez OUI ou YES.",
                         "Work drive only · Type YES or OUI."),
        "5/7": ("Saisissez le numéro du support admissible, puis validez.", "Enter the eligible device number, then confirm."),
    }
    if step in instructions and not compact_prompt:
        parts.extend([Text("ACTION ATTENDUE" if french else "ACTION REQUIRED", style="bold bright_yellow"),
                      Text(instructions[step][0 if french else 1], style="bold bright_white"), Text("")])
    info, actions = [], []
    disk = None
    destination = parts

    def close_disk():
        nonlocal disk
        if disk:
            heading, *body = disk
            if step == "5/7":
                # Keep actual selectable indices and all details, but no nested frames.
                header = Text(heading.plain, style="bold bright_white")
                entry = None
                for item in body:
                    value = item.plain.strip()
                    if not value:
                        continue
                    if re.match(r"^\[\d+\]", value):
                        if entry is not None:
                            parts.append(entry)
                        if header is not None:
                            parts.append(header)
                            header = None
                        entry = item.copy()
                    elif entry is not None:
                        # Keep field values, label and access mode on one wrapping line.
                        entry.append(" · ")
                        entry.append(item.plain, style="not bold grey70")
                    elif header is not None:
                        header.append(" · ")
                        header.append(item.plain, style="not bold grey70")
                if header is not None:
                    parts.append(header)
                if entry is not None:
                    parts.append(entry)
            else:
                parts.append(Panel(Group(*body), title=Text(heading.plain, style="bold bright_white"),
                                   title_align="left", border_style="bright_cyan", box=ROUNDED,
                                   padding=(0, 1)))
        disk = None
    for raw in lines:
        marker = raw.rstrip("\r\n")
        if marker == "\x1eVIGIL_TRIAGE_DISK":
            close_disk()
            disk = []
            destination = disk
            continue
        if marker == "\x1eVIGIL_TRIAGE_ENTRY":
            continue
        if marker == "\x1eVIGIL_TRIAGE_END_DISKS":
            close_disk()
            destination = parts
            continue
        if marker == "\x1eVIGIL_TRIAGE_INFO":
            close_disk()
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
        if (compact_prompt and step == "storage-confirmation" and line.plain.strip() in instructions[step]):
            continue
        if line.plain.strip() == title or (step == "4/7" and line.plain.strip() in {"Contrôles de sécurité USB", "USB security checks"}):
            continue
        if step == "3/7":
            for match in re.finditer(r"[█░]+", line.plain):
                line.stylize("bright_green", match.start(), match.end())
        if destination is disk and disk is not None:
            content = line.plain.strip()
            match = re.match(r"^\[(\d+)\]\s*(.*)$", content)
            if match:
                # Preserve the actual selectable index; never renumber disks.
                if any(re.match(r"^\[\d+\]", item.plain.strip()) for item in disk):
                    disk.append(Text(""))
                choice = Text(f"[{match[1]}]", style="bold bright_green")
                choice.append("  " + match[2], style="bold bright_green")
                disk.append(choice)
                continue
            if not content:
                continue
            if content.startswith("[RO]"):
                line = Text(content, style="bold bright_green")
            elif content.startswith("[?]"):
                line = Text(content, style="bold bright_yellow")
            elif content.startswith("[RW]"):
                line = Text(content, style="bold bright_white")
            else:
                line = Text(content, style="bright_white" if not disk else "grey70")
        elif line.plain.strip().startswith("["):
            line.stylize("bold")
        if step in {"1/7", "2/7"} and ("appuyez sur Entrée" in line.plain or "press Enter" in line.plain):
            continue
        if destination is info:
            warning = bool(re.search(r"❌|⚠|\b(?:échec|refusé|failed|refused|error|erreur)\b", line.plain, re.IGNORECASE))
            destination.append(Text(line.plain, style="bold bright_yellow" if step == "7/7" and warning else "grey70"))
        elif destination is actions:
            destination.append(Text(line.plain, style="bright_white"))
        else:
            destination.append(line)
    close_disk()
    heading = ("Informations de montage" if french else "Mount information") if step == "7/7" else ("Informations de triage" if french else "Triage information")
    frame_title = ("VIGIL / TRIAGE USB" if french else "VIGIL / USB TRIAGE") + " · " + step
    if step in {"confirmation", "storage-confirmation", "destination"}:
        frame_title = "VIGIL / " + title
    if compact_prompt and step in instructions:
        prompt = Text(instructions[step][0 if french else 1], style="bold bright_yellow")
        action_lines = []
        cursor_added = False
        for action in actions:
            is_input = "›" in action.plain
            line = Text(action.plain, style="bold bright_yellow" if is_input else "grey70")
            if is_input:
                line.append(" ▌", style="bold blink bright_yellow")
                cursor_added = True
            action_lines.append(line)
        if not cursor_added:
            prompt.append(" ▌", style="bold blink bright_yellow")
        body = Group(prompt, *action_lines)
        action_panel = Panel(body, title="ACTION REQUISE" if french else "ACTION REQUIRED", border_style="bright_yellow", box=ROUNDED, padding=(0, 1))
        if prompt_only:
            return action_panel
        if step == "5/7" and info:
            summary = Panel(Group(*info), title=heading, title_align="left",
                            border_style="grey50", box=ROUNDED, padding=(0, 1))
            return Group(summary, operation_frame(frame_title, Group(*parts)), action_panel)
        return Group(operation_frame(frame_title, Group(*parts), information=[(heading, Group(*info))] if info else []), action_panel)
    return operation_frame(
        frame_title,
        Group(*parts), information=[(heading, Group(*info))] if info else [],
        actions=actions)


def main():
    step, title, columns = sys.argv[1:]
    width = max(20, min(int(columns) - 1, 100))
    console = Console(width=width, force_terminal=True,
                      color_system=None if "NO_COLOR" in os.environ else "standard")
    console.print(triage_frame(step, title, sys.stdin,
                              french=os.environ.get("VIGIL_LANG", "fr") != "en"))


if __name__ == "__main__":
    main()
