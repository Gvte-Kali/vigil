"""Reusable Rich presentation components for Vigil terminal operations.

All supplied values are literal text; no evidence path is interpreted as markup.
"""
try:
    from .progress import duration, safe
except ImportError:
    from progress import duration, safe


import os

LABELS = {
    "Operator": "Opérateur", "Case": "Affaire", "Profile": "Profil", "Target": "Cible",
    "Results received": "Résultats reçus", "Current target": "Cible actuelle",
    "Non-encryption alerts (target)": "Alertes hors chiffrement (cible)",
    "Encrypted alerts (target)": "Alertes de chiffrement (cible)", "Errors (target)": "Erreurs (cible)",
    "Progress": "Progression", "Elapsed": "Durée", "Workflow elapsed": "Durée totale",
    "ETA": "Temps restant estimé", "Engine silence": "Silence moteur", "Last result": "Dernier résultat",
    "Unknown": "Inconnu", "Not recorded": "Non renseigné", "Counters": "Compteurs",
    "Live progress": "Progression en direct", "Recent events": "Événements récents",
    "No notable events": "Aucun événement notable", "Scanning": "Analyse en cours",
    "Waiting for engine output": "Attente du moteur", "Activity": "Activité",
    "Phase": "Phase", "Files visited": "Fichiers parcourus", "VIGIL / ADDITIONAL CHECKS": "VIGIL / CONTRÔLES COMPLÉMENTAIRES",
    "Threat indicators": "Indicateurs de menace", "Suspicious indicators": "Indicateurs suspects",
    "Uninspected indicators": "Indicateurs non inspectés", "Informational indicators": "Indicateurs informatifs",
    "Preparing rules": "Préparation des règles", "Preparing YARA rules": "Préparation des règles YARA",
    "Inspecting files": "Inspection des fichiers", "PDF checks": "Contrôles PDF",
    "Office checks": "Contrôles Office", "Shortcut checks": "Contrôles des raccourcis",
    "YARA matching": "Analyse YARA", "Signature checks": "Contrôles des signatures",
    "Engine": "Moteur", "Signatures": "Signatures", "Options": "Options",
    "VIGIL / RESULT": "VIGIL / RÉSULTAT", "VIGIL / CORRELATION": "VIGIL / CORRÉLATION",
    "deep": "Approfondi", "standard": "Standard",
    "threat": "menace", "suspicious": "suspect", "uninspected": "non inspecté",
    "outdated": "obsolète", "current": "à jour", "unknown": "non vérifié",
}


def ui(text):
    return LABELS.get(text, text) if os.environ.get("VIGIL_LANG") == "fr" else text


def phrase(fr, en):
    return fr if os.environ.get("VIGIL_LANG") == "fr" else en


def workflow_title(title):
    phase = os.environ.get("VIGIL_WORKFLOW_PHASE", "")
    return phase + " · " + title if phase else title


def workflow_overview():
    """Stage navigation, not a fabricated whole-workflow percentage."""
    import re
    from rich.text import Text
    match = re.match(r"^\[(\d+)/5\]", os.environ.get("VIGIL_WORKFLOW_PHASE", ""))
    if not match:
        return None
    current = int(match[1])
    stages = [
        phrase("Triage / montage", "Triage / mount"),
        "ClamAV",
        phrase("Contrôles", "Additional checks"),
        phrase("Finalisation", "Finalization"),
        "PDF",
    ]
    text = Text()
    for index, name in enumerate(stages, 1):
        if index > 1:
            text.append("  ·  ", style="dim")
        text.append(f"[{index}] {name}", style="bold bright_cyan" if index == current else "bright_white" if index < current else "dim bright_white")
    return text


def value_style(key, value):
    """Semantic styles only; never infer a verdict from arbitrary evidence text."""
    if key in {"Progress", "Results received", "Files visited", "Elapsed", "Workflow elapsed", "ETA"}:
        return "bold bright_cyan"
    if key in {"Engine", "Signatures"} and any(word in str(value).casefold() for word in ("obsolète", "outdated", "stale", "non vérifié", "unknown", "not verified")):
        return "bold bright_yellow"
    if key in {"Engine silence"}:
        try:
            return "bold bright_yellow" if int(str(value).split()[0]) >= 15 else "bright_white"
        except (ValueError, IndexError):
            pass
    if key in {"Non-encryption alerts (target)", "Encrypted alerts (target)", "Errors (target)", "Threat indicators", "Suspicious indicators", "Uninspected indicators"}:
        try:
            return ("bold bright_red" if key in {"Errors (target)", "Threat indicators", "Non-encryption alerts (target)"} else "bold bright_yellow") if int(value) else "bright_green"
        except (ValueError, TypeError):
            pass
    return "bright_white"


def key_values(rows, *, neutral=False):
    from rich.table import Table
    from rich.text import Text
    table = Table.grid(padding=(0, 1))
    table.add_column(style="grey70" if neutral else "cyan")
    table.add_column(ratio=1, overflow="fold")
    for key, value in rows:
        style = value_style(key, value)
        if neutral and style == "bright_white":
            style = "grey70"
        table.add_row(Text(safe(ui(key))), Text(safe(value), style=style))
    return table


def panel(title, content):
    from rich.panel import Panel
    from rich.box import ROUNDED
    from rich.text import Text
    return Panel(content, title=Text(safe(title), style="bold cyan"), title_align="left",
                 border_style="cyan", box=ROUNDED, padding=(0, 1))


def information_panel(title, content):
    """Neutral secondary information, outside the active operation frame."""
    from rich.panel import Panel
    from rich.box import ROUNDED
    from rich.text import Text
    return Panel(content, title=Text(safe(title), style="grey70"), title_align="left",
                 border_style="grey50", box=ROUNDED, padding=(0, 1))


def operation_frame(title, content, *, information=(), actions=()):
    """Common composition for both interactive triage and live operations.

    Renderables are built by the caller from literal text or trusted widgets.
    The caller owns lifecycle, input, and operation status; this function never
    starts a second Live session or modifies the terminal.
    """
    from rich.console import Group
    from rich.text import Text
    blocks = [panel(title, content)]
    for heading, body in information:
        blocks.append(information_panel(heading, body))
    blocks.extend(Text(safe(action), style="bright_white") if isinstance(action, str)
                  else action for action in actions)
    return Group(*blocks)


def operation_dashboard(title, context, metrics, status, events=(), *, separate_information=True):
    from rich.console import Group
    from rich.text import Text
    from rich.progress_bar import ProgressBar
    percent, detail, rows = status
    overview = workflow_overview()
    components = [overview] if overview is not None else []
    secondary = []
    if context:
        if separate_information:
            secondary.append((phrase("Informations complémentaires", "Additional information"),
                              key_values(context, neutral=True)))
        else:
            components.append(key_values(context))
    if metrics:
        components.append(key_values(metrics))
    components.append(Text(safe(detail), style="bold bright_yellow" if detail.startswith(ui("Waiting for engine output")) else "bold bright_cyan"))
    if percent is not None:
        components.append(ProgressBar(total=100, completed=max(0, min(100, percent)),
                                      complete_style="cyan", finished_style="green"))
    components.append(key_values(rows))
    if events:
        components.append(Text(ui("Recent events"), style="bold cyan"))
        components.extend(Text(safe(event), style="yellow") for event in events)
    return operation_frame(workflow_title(ui(title)), Group(*components), information=secondary)


def workflow_elapsed(detail):
    prefix, separator, _ = detail.partition(" | ")
    return [("Workflow elapsed", prefix.removeprefix("Total "))] if separator and prefix.startswith("Total ") else []


def scan_dashboard(state, elapsed, dots, percent, detail, *, total, offset, expected,
                   target_index, target_count, elapsed_offset, rate, context, events):
    import time
    completed, alerts, encrypted, errors, last_output, latest = state
    cumulative = offset + completed
    quiet = time.monotonic() - last_output
    recent_rate = rate.rate()
    eta = ("~" + duration((expected - cumulative) / recent_rate)
           if recent_rate and 0 < cumulative < expected and quiet < 15 else ui("Unknown"))
    return operation_dashboard(
        "VIGIL / CLAMAV", context,
        [("Results received", f"{cumulative}/{expected if expected >= 0 else '?'}"),
         ("Non-encryption alerts (target)", alerts),
         ("Encrypted alerts (target)", encrypted), ("Errors (target)", errors)],
        (percent, ui("Waiting for engine output" if quiet >= 15 else "Scanning") + dots,
         [(phrase("Partition", "Partition"), f"{target_index}/{target_count}"),
          ("Progress", f"{percent}%" if percent is not None else ui("Unknown")),
          ("Elapsed", duration(elapsed + elapsed_offset)), *workflow_elapsed(detail), ("ETA", eta),
          ("Engine silence", f"{int(quiet)} s"), ("Last result", latest or "—")]),
        events,
    )

def transfer_dashboard(title, label, total, human_size, rate, *, context=None):
    """Keep the animated status separate from stable transfer metrics."""
    def render(state, elapsed, dots, percent, detail):
        from rich.console import Group
        from rich.progress_bar import ProgressBar
        from rich.text import Text
        done, = state
        speed = rate()
        unknown = ui("Unknown")
        eta = "~" + duration((total - done) / speed) if speed and done < total else unknown
        rows = key_values([
            (phrase("Statut", "Status"), label + dots),
            ("Progress", f"{percent:.1f}%" if percent is not None else unknown),
            (phrase("Volume transféré", "Transferred"), f"{human_size(done)} / {human_size(total)}"),
            (phrase("Débit", "Rate"), human_size(speed) + "/s" if speed else unknown),
            ("Elapsed", duration(elapsed)),
            ("ETA", eta),
            *workflow_elapsed(detail),
        ])
        parts = [key_values(context()), Text("")] if context else []
        parts.append(rows)
        if percent is not None:
            # Clone copy only: a full-cell bar is thicker than Rich's thin line.
            # Keep numeric percentage and volume visible independently of color.
            if context is not None and label in {"Copie", "Copy"}:
                class ThickCopyBar:
                    def __rich_console__(self, console, options):
                        width = max(1, options.max_width)
                        filled = min(width, max(0, int(width * percent / 100)))
                        yield Text("█" * filled + "░" * (width - filled),
                                   style="bright_green")

                parts.append(ThickCopyBar())
            else:
                parts.append(ProgressBar(total=100, completed=percent, complete_style="cyan", finished_style="green"))
        return operation_frame(workflow_title(title), Group(*parts))
    return render


def activity_dashboard(title):
    """Generic indeterminate/determinate operation view using the existing heartbeat."""
    def render(state, elapsed, dots, percent, detail):
        from rich.console import Group
        overview = workflow_overview()
        rows = key_values([("Activity", detail), *workflow_elapsed(detail),
                           ("Elapsed", duration(elapsed)),
                           ("Progress", f"{percent:.1f}%" if percent is not None else ui("Unknown"))])
        return operation_frame(workflow_title(ui(title)), Group(overview, rows) if overview is not None else rows)
    return render


def enrichment_dashboard(state, elapsed, dots, percent, detail):
    label, count, metrics, events = state
    return operation_dashboard("VIGIL / ADDITIONAL CHECKS",
        [], [("Files visited", count), *metrics],
        (None, ui(label) + dots, [("Elapsed", duration(elapsed)), *workflow_elapsed(detail), ("ETA", ui("Unknown"))]), events)


def result_panel(title, rows, *, stream=None):
    """Printable final result, with a plain fallback for logs and missing Rich."""
    import os
    import sys
    stream = sys.stdout if stream is None else stream
    if not stream.isatty() or os.environ.get("VIGIL_EMBEDDED_TERMINAL") == "1" or os.environ.get("TERM") == "dumb":
        for key, value in rows:
            print(f"{safe(ui(key))}: {safe(value)}", file=stream)
        return
    try:
        from rich.console import Console
        Console(file=stream, color_system=None if "NO_COLOR" in os.environ else "auto").print(panel(ui(title), key_values(rows)))
    except ImportError:
        for key, value in rows:
            print(f"{safe(key)}: {safe(value)}", file=stream)


def session_panel(title, lines, *, stream=None):
    """Static session frame; never owns input or starts a live display."""
    import sys
    stream = sys.stdout if stream is None else stream
    lines = list(lines)
    if not stream.isatty() or os.environ.get("TERM", "dumb") == "dumb" or os.environ.get("VIGIL_EMBEDDED_TERMINAL") == "1":
        for line in lines:
            print(safe(line), file=stream)
        return
    try:
        import re
        from rich.console import Console, Group
        from rich.text import Text
        styles = {"OK": "green", "INFO": "cyan", "WARN": "yellow", "FAIL": "red",
                  "SKIP": "grey70", "RUN": "cyan", "WAIT": "yellow"}
        body = []
        for line in lines:
            match = re.match(r"^\[\s*(OK|INFO|WARN|FAIL|SKIP|RUN|WAIT)\s*\]", line)
            if match:
                value = Text(safe(line[:match.end()]), style="bold " + styles[match[1]])
                value.append(safe(line[match.end():]))
            else:
                value = Text(safe(line))
            body.append(value)
        Console(file=stream, color_system=None if "NO_COLOR" in os.environ else "auto",
                markup=False, highlight=False).print(operation_frame(title, Group(*body)))
    except ImportError:
        for line in lines:
            print(safe(line), file=stream)
