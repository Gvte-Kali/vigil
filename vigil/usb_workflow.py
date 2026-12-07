#!/usr/bin/env python3
"""Run the interactive USB workflow with one renderer and one output owner."""
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vigil.render_client import send

FR = ["Préparation de l’environnement", "Détection des périphériques",
      "Contrôles de sécurité USB", "Sélection des supports", "Montage en lecture seule",
      "Intégrité SHA-256", "Recensement des fichiers", "Détection MIME",
      "Construction de l’index", "Génération du rapport PDF"]
EN = ["Prepare environment", "Detect devices", "USB security checks",
      "Select media", "Read-only mounting", "SHA-256 integrity", "File inventory",
      "MIME detection", "Build index", "Generate PDF report"]


def inherited_lease():
    """Forward only Core's validated lock descriptor, not arbitrary open FDs."""
    value = os.environ.get("VIGIL_DEVICE_LEASE", "")
    if not value.isdecimal():
        return ()
    fd = int(value)
    try:
        info = os.fstat(fd)
        lock = os.stat("/run/lock")
        if fd >= 3 and stat.S_ISDIR(info.st_mode) and (info.st_dev, info.st_ino) == (lock.st_dev, lock.st_ino):
            return (fd,)
    except (OSError, OverflowError):
        pass
    return ()


def run(command):
    lease = inherited_lease()
    if not (sys.stdin.isatty() and sys.stdout.isatty()) or os.environ.get("TERM") == "dumb" or os.environ.get("VIGIL_EMBEDDED_TERMINAL") == "1" or os.environ.get("VIGIL_SCAN_VERBOSE") == "1":
        return subprocess.call(command, pass_fds=lease)
    import time
    import shutil
    env = os.environ.copy()
    fr = env.get("VIGIL_LANG", "fr") != "en"
    with tempfile.TemporaryDirectory(prefix="vigil-render-") as directory:
        endpoint = str(Path(directory) / "render.sock")
        size = shutil.get_terminal_size((100, 40))
        env.update(VIGIL_RENDER_SOCKET=endpoint,
                   VIGIL_RENDER_CLIENT=str(Path(__file__).with_name("render_client.py")),
                   VIGIL_RENDER_ROWS=str(size.lines), VIGIL_RENDER_WIDTH=str(size.columns),
                   VIGIL_USB_WORKFLOW="1", VIGIL_LANG="fr" if fr else "en")
        # Print the logo before the single live owner starts.
        subprocess.run(["/usr/bin/bash", "-c", '. "$1"; vigil_logo', "vigil", str(Path(__file__).resolve().parents[1] / "scripts/lib/vigil-terminal.sh")], env=env, check=False)
        renderer = subprocess.Popen([sys.executable, str(Path(__file__).with_name("render_session.py")), "--socket", endpoint],
                                    stdin=subprocess.DEVNULL, env=env)
        child = None
        try:
            for _ in range(100):
                if Path(endpoint).is_socket() or renderer.poll() is not None:
                    break
                time.sleep(.025)
            if not send({"type": "workflow-start", "steps": FR if fr else EN}, endpoint):
                renderer.terminate()
                renderer.wait()
                return subprocess.call(command, pass_fds=lease)
            # stdin stays on the real terminal; silent reads remain with the shell.
            child = subprocess.Popen(command, env=env, pass_fds=lease, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, errors="backslashreplace")
            batch = []
            def flush():
                if batch:
                    if not send({"type": "workflow-output", "lines": batch}, endpoint):
                        for line in batch:
                            print(line, flush=True)
                    batch.clear()
            for line in child.stdout:
                line = line.rstrip("\r\n")
                if line:
                    batch.append(line)
                    # Flush immediately so security messages are visible, including
                    # during interactive selection; the renderer groups by step.
                    flush()
            code = child.wait()
            send({"type": "workflow-end", "code": code}, endpoint)
            return code if code >= 0 else 128-code
        except KeyboardInterrupt:
            if child is not None and child.poll() is None:
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    child.terminate()
                    child.wait()
            send({"type": "workflow-end", "code": 130}, endpoint)
            return 130
        finally:
            if child is not None and child.poll() is None:
                child.terminate()
                child.wait()
            if renderer.poll() is None:
                send({"type": "close"}, endpoint)
                try:
                    renderer.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    renderer.terminate()
                    renderer.wait()


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
