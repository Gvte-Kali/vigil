"""Terminal presentation for acquisition phases, independent of block I/O."""
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from vigil.progress import LiveActivity, TransferProgress, duration, interactive, embedded_progress


def graphical_acquisition():
    if not (interactive(sys.stdout) and os.environ.get("VIGIL_VISUAL_PANELS") == "1"
            and not embedded_progress() and os.environ.get("VIGIL_SCAN_VERBOSE") != "1"
            and not os.environ.get("VIGIL_RENDER_SOCKET")):
        return False
    try:
        import rich
    except ImportError:
        return False
    return True


def begin_acquisition():
    """Enable shared panels only after the operator confirms the destination."""
    os.environ["VIGIL_VISUAL_PANELS"] = "1"
    if interactive(sys.stdout) and not embedded_progress() and os.environ.get("VIGIL_SCAN_VERBOSE") != "1":
        print("\033[2J\033[H", end="", flush=True)


def result(title, rows):
    from vigil.terminal_panels import result_panel
    result_panel(title, rows)



def tr(french, english):
    return english if os.environ.get("VIGIL_LANG") == "en" else french


def sync_notice():
    return tr(
        "La copie logique est terminée. Vigil procède maintenant à la synchronisation des écritures "
        "en attente vers le support de destination.\n\n"
        "Cette étape peut prendre plusieurs minutes selon le volume de données, les performances du "
        "support, son interface de connexion et son système de fichiers.\n\n"
        "Ne débranchez pas le périphérique avant la fin de l’opération.",
        "The logical copy is complete. Vigil is flushing pending writes to the destination.\n\n"
        "This can take several minutes depending on the amount of data, the drive, its connection "
        "and its filesystem.\n\nDo not disconnect the device until this operation is complete.",
    )


def accent(text):
    return f"\033[96m{text}\033[0m" if "NO_COLOR" not in os.environ else text


def human_size(value):
    value = float(value)
    units = tr(("o", "Kio", "Mio", "Gio", "Tio", "Pio"), ("B", "KiB", "MiB", "GiB", "TiB", "PiB"))
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}"
        value /= 1024


class Progress(TransferProgress):
    def __init__(self, label, total, *, context=None):
        super().__init__(label, total, human_size, quiet_success=graphical_acquisition() or os.environ.get("VIGIL_ACQUISITION_WORKFLOW") == "1", context=context)


@contextmanager
def indeterminate(label, *, clock=time.monotonic, notice=None, context=None):
    heading = f"{label}…"
    graphical = graphical_acquisition()
    dashboard = None
    if graphical:
        from rich.console import Group
        from rich.text import Text
        from vigil.terminal_panels import operation_frame, key_values, information_panel
        def dashboard(state, elapsed, dots, percent, detail):
            rows = key_values([(tr("Statut", "Status"), label + dots),
                               ("Elapsed", duration(elapsed))])
            if context:
                rows = Group(key_values(context()), Text(""), rows)
            if notice:
                rows = Group(rows, information_panel(tr("Informations complémentaires", "Additional information"), Text(notice)))
            return operation_frame("VIGIL / " + label.upper(), rows)
    elif os.environ.get("VIGIL_ACQUISITION_WORKFLOW") == "1":
        if notice:
            from vigil.render_client import send
            if not send({"type": "notice", "text": notice}):
                print(notice, flush=True)
    else:
        if notice:
            print("\n" + notice, flush=True)
        print("\n" + (accent(heading) if interactive(sys.stdout) else heading), flush=True)
    def format_activity(state, elapsed, dots):
        # The graphical dashboard already displays elapsed time on its own row.
        detail = label + dots
        if not (graphical or os.environ.get("VIGIL_ACQUISITION_WORKFLOW") == "1"):
            detail += " | " + duration(elapsed)
        return None, detail

    with LiveActivity(label, stream=sys.stdout, clock=clock, dashboard=dashboard,
                      quiet_success=graphical or os.environ.get("VIGIL_ACQUISITION_WORKFLOW") == "1",
                      formatter=format_activity) as activity:
        yield
        activity.outcome("Completed", label)
