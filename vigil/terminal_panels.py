"""Reusable Rich presentation components for Vigil terminal operations.

All supplied values are literal text; no evidence path is interpreted as markup.
"""
try:
    from .progress import duration, safe
except ImportError:
    from progress import duration, safe


def key_values(rows):
    from rich.table import Table
    from rich.text import Text
    table = Table.grid(padding=(0, 1))
    table.add_column(style="cyan")
    table.add_column(ratio=1, overflow="fold")
    for key, value in rows:
        table.add_row(Text(safe(key)), Text(safe(value)))
    return table


def panel(title, content):
    from rich.panel import Panel
    from rich.box import ROUNDED
    from rich.text import Text
    return Panel(content, title=Text(safe(title), style="bold cyan"), title_align="left",
                 border_style="cyan", box=ROUNDED, padding=(0, 1))


def operation_dashboard(title, context, metrics, status, events=()):
    from rich.console import Group
    from rich.text import Text
    from rich.progress_bar import ProgressBar
    context_panel = panel(title, key_values(context))
    # Vertical key/value layout remains readable on narrow terminals.
    values = panel("Counters", key_values(metrics))
    percent, detail, rows = status
    components = [Text(safe(detail), style="bold cyan")]
    if percent is not None:
        components.append(ProgressBar(total=100, completed=max(0, min(100, percent))))
    components.append(key_values(rows))
    progress = panel("Live progress", Group(*components))
    recent = panel("Recent events", Group(*(Text(safe(event)) for event in events))
                   if events else Text("No notable events", style="dim"))
    return Group(context_panel, values, progress, recent)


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
           if recent_rate and 0 < cumulative < expected and quiet < 15 else "Unknown")
    return operation_dashboard(
        "VIGIL / CLAMAV", context,
        [("Results received", f"{cumulative}/{expected if expected >= 0 else '?'}"),
         ("Current target", f"{completed}/{total if total >= 0 else '?'}"),
         ("Non-encryption alerts (target)", alerts), ("Encrypted alerts (target)", encrypted),
         ("Errors (target)", errors)],
        (percent, ("Waiting for engine output" if quiet >= 15 else "Scanning") + dots,
         [("Target", f"{target_index}/{target_count}"),
          ("Progress", f"{percent}%" if percent is not None else "Unknown"),
          ("Elapsed", duration(elapsed + elapsed_offset)), *workflow_elapsed(detail), ("ETA", eta),
          ("Engine silence", f"{int(quiet)} s"), ("Last result", latest or "—")]),
        events,
    )

def activity_dashboard(title):
    """Generic indeterminate/determinate operation view using the existing heartbeat."""
    def render(state, elapsed, dots, percent, detail):
        return panel(title, key_values([("Activity", detail),
                                        ("Elapsed", duration(elapsed)),
                                        ("Progress", f"{percent:.1f}%" if percent is not None else "Unknown")]))
    return render


def enrichment_dashboard(state, elapsed, dots, percent, detail):
    label, count, metrics, events = state
    return operation_dashboard("VIGIL / ADDITIONAL CHECKS",
        [("Phase", label)], [("Files visited", count), *metrics],
        (None, label + dots, [("Elapsed", duration(elapsed)), *workflow_elapsed(detail), ("ETA", "Unknown")]), events)


def result_panel(title, rows, *, stream=None):
    """Printable final result, with a plain fallback for logs and missing Rich."""
    import os
    import sys
    stream = sys.stdout if stream is None else stream
    if not stream.isatty() or os.environ.get("VIGIL_EMBEDDED_TERMINAL") == "1" or os.environ.get("TERM") == "dumb":
        for key, value in rows:
            print(f"{safe(key)}: {safe(value)}", file=stream)
        return
    try:
        from rich.console import Console
        Console(file=stream, color_system=None if "NO_COLOR" in os.environ else "auto").print(panel(title, key_values(rows)))
    except ImportError:
        for key, value in rows:
            print(f"{safe(key)}: {safe(value)}", file=stream)
