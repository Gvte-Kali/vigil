"""Terminal presentation for acquisition phases, independent of block I/O."""
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from vigil.progress import LiveActivity, TransferProgress, duration, interactive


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
    def __init__(self, label, total):
        super().__init__(label, total, human_size)


@contextmanager
def indeterminate(label, *, clock=time.monotonic):
    heading = f"{label}…"
    print("\n" + (accent(heading) if interactive(sys.stdout) else heading), flush=True)
    with LiveActivity(label, stream=sys.stdout, clock=clock,
                      formatter=lambda state, elapsed, dots:
                      (None, label + dots + " | " + duration(elapsed))) as activity:
        yield
        activity.outcome("Completed", label)
