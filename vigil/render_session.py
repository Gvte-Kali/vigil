"""Persistent terminal renderer; JSON lines in, Rich frames out.

This transport is presentation-only. It executes no commands and does not
read operator input. The workflow retains device policy and exit status.
"""
import json
import math
import os
import sys
import socket
import signal
import re
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rich.console import Console, Group
from rich.live import Live
from rich.text import Text
from vigil.progress import safe
from vigil.terminal_panels import operation_frame, key_values, operation_dashboard, information_panel, phrase
from vigil.triage_view import triage_frame

MAX_EVENT = 1024 * 1024


def string(value):
    if not isinstance(value, str):
        raise ValueError("expected string")
    return safe(value)


def rows(value):
    if not isinstance(value, list):
        raise ValueError("expected rows")
    result = []
    for row in value:
        if not isinstance(row, list) or len(row) != 2:
            raise ValueError("expected key/value pair")
        key, val = row
        if not isinstance(val, (str, int, float)):
            raise ValueError("invalid row value")
        result.append((string(key), val))
    return result


def event_frame(event):
    if not isinstance(event, dict) or event.get("version") != 1:
        raise ValueError("unsupported event version")
    kind = event.get("type")
    title = string(event.get("title", "VIGIL"))
    if kind == "triage":
        step = string(event["step"])
        if step not in {f"{i}/7" for i in range(1, 8)}:
            raise ValueError("invalid triage step")
        lines = event["lines"]
        if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
            raise ValueError("invalid triage lines")
        # Legacy triage framing is trusted only on the private workflow channel.
        return triage_frame(step, title, lines, french=event.get("language") == "fr")
    if kind == "activity":
        percent = event.get("percent")
        if percent is not None and (not isinstance(percent, (int, float))
                or isinstance(percent, bool) or not math.isfinite(percent)
                or not 0 <= percent <= 100):
            raise ValueError("invalid progress")
        return operation_dashboard(title, rows(event.get("context", [])),
                                   rows(event.get("metrics", [])),
                                   (percent, string(event.get("detail", "")),
                                    rows(event.get("status", []))))
    if kind == "rendered":
        lines = event.get("lines")
        if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
            raise ValueError("invalid rendered lines")
        return Group(*(Text.from_ansi(line) for line in lines))
    if kind == "result":
        return operation_frame(title, key_values(rows(event.get("rows", []))))
    raise ValueError("unknown event type")


def serve(source, console, *, live_factory=Live, acknowledge=None):
    """One Live instance for a sequence; explicit release before input/notices.

    EOF preserves the last frame. A release commits the current frame to the
    scrollback and suspends the live owner before external terminal writes.
    """
    live = None
    current = None
    notices = deque(maxlen=5)
    findings = deque(maxlen=5)
    finding_count = 0

    def composed():
        blocks = []
        if notices:
            blocks.append(information_panel(phrase("Informations complémentaires", "Additional information"),
                          Group(*(Text(item, style="grey70") for item in notices))))
        blocks.append(current)
        if findings:
            heading = phrase("Détections ClamAV", "ClamAV detections") + f" · {finding_count}"
            lines = []
            if finding_count > len(findings):
                lines.append(Text(phrase("Dernières détections · liste complète dans le journal ClamAV",
                                         "Latest detections · full list in ClamAV log"), style="grey70"))
            for item in findings:
                encrypted = "Heuristics.Encrypted." in item
                label = phrase("[CHIFFRÉ] ", "[ENCRYPTED] ") if encrypted else phrase("[DÉTECTION] ", "[DETECTION] ")
                lines.append(Text(label + item, style="yellow" if encrypted else "bright_red"))
            blocks.append(information_panel(heading, Group(*lines)))
        return Group(*blocks)

    try:
        for line in source:
            try:
                if len(line) > MAX_EVENT:
                    raise ValueError("event too large")
                event = json.loads(line)
                if isinstance(event, dict) and event.get("version") == 1 and event.get("type") in {"release", "erase"}:
                    if live is not None:
                        if event["type"] == "erase":
                            live.transient = True
                        live.stop()
                        live = None
                    current = None
                    notices.clear()
                    if acknowledge is not None:
                        acknowledge("OK")
                    continue
                if isinstance(event, dict) and event.get("version") == 1 and event.get("type") == "notice":
                    message = safe(Text.from_ansi(str(event.get("text", ""))).plain)
                    # Critical warnings remain permanent; routine diagnostics share a bounded panel.
                    critical = bool(re.search(r"❌|⚠|🚨|\b(?:error|failed|refused|warning|erreur|échec|refusé|found)\b", message, re.I))
                    detection = message.endswith(" FOUND") and ": " in message
                    if detection:
                        finding_count += 1
                        findings.append(message)
                        if live is not None:
                            live.update(composed(), refresh=True)
                        else:
                            console.print(Text(message, style="bright_red"))
                    elif critical or live is None:
                        console.print(Text(message, style="yellow" if critical else None))
                    else:
                        notices.append(message)
                        live.update(composed(), refresh=True)
                    if acknowledge is not None:
                        acknowledge("OK")
                    continue
                if isinstance(event, dict) and event.get("version") == 1 and event.get("type") == "close":
                    if live is not None:
                        live.stop()
                        live = None
                    if acknowledge is not None:
                        acknowledge("OK")
                    break
                if isinstance(event, dict):
                    phase = event.get("workflow_phase")
                    if isinstance(phase, str):
                        os.environ["VIGIL_WORKFLOW_PHASE"] = safe(phase)
                frame = event_frame(event)
            except (ValueError, KeyError, TypeError) as error:
                # A bad presentation event must not be interpreted as success.
                if live is not None:
                    live.stop()
                    live = None
                console.print(Text("Vigil renderer: " + safe(error), style="yellow"))
                if acknowledge is not None:
                    acknowledge("ERROR")
                continue
            current = frame
            if live is None:
                live = live_factory(composed(), console=console, auto_refresh=False,
                                    transient=False, redirect_stdout=False,
                                    redirect_stderr=False)
                live.start(refresh=True)
            else:
                live.update(composed(), refresh=True)
            if acknowledge is not None:
                acknowledge("OK")
    finally:
        if live is not None:
            live.stop()


def serve_socket(path, console):
    """One workflow-owned listener, local private directory, synchronous ACK."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(path)
        os.chmod(path, 0o600)
        listener.listen(8)
        connection = None

        def events():
            nonlocal connection
            while True:
                connection, _ = listener.accept()
                with connection:
                    with connection.makefile("r", encoding="utf-8") as incoming:
                        line = incoming.readline(MAX_EVENT + 1)
                    if line:
                        yield line
                connection = None

        def ack(status):
            if connection is not None:
                try:
                    connection.sendall((status + "\n").encode())
                except OSError:
                    pass

        serve(events(), console, acknowledge=ack)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--socket":
        console = Console(file=sys.stdout, force_terminal=True,
                          color_system=None if "NO_COLOR" in os.environ else "auto",
                          markup=False, highlight=False)
        def stop(signum, frame):
            raise KeyboardInterrupt
        signal.signal(signal.SIGTERM, stop)
        try:
            serve_socket(sys.argv[2], console)
        except KeyboardInterrupt:
            pass
        return
    if len(sys.argv) == 3 and sys.argv[1] == "--terminal-fd":
        with os.fdopen(int(sys.argv[2]), "w", encoding="utf-8", closefd=False) as terminal:
            console = Console(file=terminal, force_terminal=True,
                              color_system=None if "NO_COLOR" in os.environ else "auto",
                              markup=False, highlight=False)
            print("READY", flush=True)
            serve(sys.stdin, console, acknowledge=lambda status: print(status, flush=True))
    else:
        console = Console(file=sys.stdout, force_terminal=sys.stdout.isatty(),
                          color_system=None if "NO_COLOR" in os.environ else "auto",
                          markup=False, highlight=False)
        serve(sys.stdin, console)


if __name__ == "__main__":
    main()
