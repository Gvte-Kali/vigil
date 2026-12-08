#!/usr/bin/env python3
"""Run the interactive USB workflow with one renderer and one output owner."""
import json
import os
import secrets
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


def run(command, *, steps=None, raw_acquisition=False):
    if steps is None:
        steps = FR if os.environ.get('VIGIL_LANG', 'fr') != 'en' else EN
    lease = inherited_lease()
    def plain():
        if raw_acquisition:
            print("Vigil : " + ("shared renderer unavailable; plain display." if os.environ.get("VIGIL_LANG") == "en" else "moteur commun indisponible ; affichage de secours."), flush=True)
        try:
            code = subprocess.call(command, pass_fds=lease)
        except KeyboardInterrupt:
            return 130
        return code if code >= 0 else 128 - code

    if not (sys.stdin.isatty() and sys.stdout.isatty()) or os.environ.get("TERM") == "dumb" or os.environ.get("VIGIL_EMBEDDED_TERMINAL") == "1" or os.environ.get("VIGIL_SCAN_VERBOSE") == "1":
        return plain()
    import time
    import shutil
    env = os.environ.copy()
    fr = env.get("VIGIL_LANG", "fr") != "en"
    size = shutil.get_terminal_size((100, 40))
    if size.lines < 18 or size.columns < 32:
        # Keep prompts attached directly to small terminals. The legacy views
        # can fall back to plain text without waiting on a buffered pipe.
        return plain()
    with tempfile.TemporaryDirectory(prefix="vigil-render-") as directory:
        endpoint = str(Path(directory) / "render.sock")
        marker = "\x1eVIGIL_EVENT_" + secrets.token_hex(16) + " "
        env.update(VIGIL_RENDER_SOCKET=endpoint,
                   VIGIL_WORKFLOW_MARKER=marker,
                   VIGIL_RENDER_CLIENT=str(Path(__file__).with_name("render_client.py")),
                   VIGIL_RENDER_ROWS=str(size.lines), VIGIL_RENDER_WIDTH=str(size.columns),
                   VIGIL_STEP_WORKFLOW="1", VIGIL_USB_WORKFLOW="1", VIGIL_LANG="fr" if fr else "en")
        if raw_acquisition:
            env.update(VIGIL_RAW_WORKFLOW="1", VIGIL_ACQUISITION_WORKFLOW="1",
                       VIGIL_VISUAL_PANELS="1", VIGIL_STEP_WORKFLOW="0", VIGIL_USB_WORKFLOW="0")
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
            if not send({"type": "workflow-start", "steps": steps}, endpoint):
                renderer.terminate()
                renderer.wait()
                return plain()
            # stdin stays on the real terminal; silent reads remain with the shell.
            # The child uses the same pipe for human output and shell events.
            # Keep its original writer even inside shell redirections/pipelines.
            reader, writer = os.pipe()
            with os.fdopen(reader, encoding="utf-8", errors="backslashreplace", newline="") as output:
                try:
                    env["VIGIL_WORKFLOW_EVENT_FD"] = str(writer)
                    child = subprocess.Popen(command, env=env, pass_fds=(*lease, writer),
                                             stdout=writer, stderr=subprocess.STDOUT)
                finally:
                    os.close(writer)
                for line in output:
                    line = line.rstrip("\r\n")
                    if marker in line:
                        before, _, payload = line.partition(marker)
                        if before and not send({"type": "workflow-output", "lines": [before]}, endpoint):
                            print(before, flush=True)
                        try:
                            event = json.loads(payload)
                        except ValueError:
                            print(payload, flush=True)
                            continue
                        if not isinstance(event, dict):
                            print(payload, flush=True)
                            continue
                        if not send(event, endpoint):
                            for detail in event.get("lines", []):
                                print(detail, flush=True)
                        continue
                    if line and not send({"type": "workflow-output", "lines": [line]}, endpoint):
                        print(line, flush=True)
            code = child.wait()
            send({"type": "workflow-end", "code": code}, endpoint)
            return code if code >= 0 else 128 - code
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
    import argparse
    parser = argparse.ArgumentParser(description="Run an operation with a shared step renderer")
    parser.add_argument("--steps", help="JSON array of localized step labels")
    parser.add_argument("--raw-acquisition", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command
    if command[:1] == ["--"]:
        command = command[1:]
    if not command:
        parser.error("command required")
    steps = json.loads(args.steps) if args.steps else None
    if steps is not None and (not isinstance(steps, list) or not 1 <= len(steps) <= 30 or not all(isinstance(step, str) and step for step in steps)):
        parser.error("invalid steps")
    sys.exit(run(command, steps=steps, raw_acquisition=args.raw_acquisition))
