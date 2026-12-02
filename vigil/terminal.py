"""Use the shared script logo in Vigil's Python entry points."""
import subprocess
import sys
from pathlib import Path

from .entity import legacy_base


def _logo_command():
    base = legacy_base()
    library = base / "scripts/lib/vigil-terminal.sh"
    logo = base / "data/icons/vigil.svg"
    if not library.is_file():
        shared = Path(sys.prefix) / "share/vigil"
        library = shared / "scripts/vigil-terminal.sh"
        logo = shared / "vigil.svg"
    if library.is_file():
        return ["/bin/sh", "-c", '. "$1"; vigil_logo "$2"', "vigil", str(library), str(logo)]
    return None


def show_logo(*, stream=None):
    if stream is None:
        stream = sys.stdout
    if argv := _logo_command():
        subprocess.run(argv, stdout=stream, check=False)
    else:
        print("Vigil", file=stream)


def logo_text():
    """Render the same logo into a toolkit-managed results pane."""
    if argv := _logo_command():
        import os

        try:
            result = subprocess.run(argv, env={**os.environ, "VIGIL_LOGO_CAPTURE": "1"},
                                    capture_output=True, text=True, timeout=3, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return "Vigil"
        return result.stdout or "Vigil"
    return "Vigil"
