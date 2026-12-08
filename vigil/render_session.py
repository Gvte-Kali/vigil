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


def event_frame(event, *, compact_prompt=False, prompt_only=False):
    if not isinstance(event, dict) or event.get("version") != 1:
        raise ValueError("unsupported event version")
    kind = event.get("type")
    title = string(event.get("title", "VIGIL"))
    if kind == "triage":
        step = string(event["step"])
        if step not in {"storage-confirmation", "confirmation", "destination"} and step not in {f"{i}/7" for i in range(1, 8)}:
            raise ValueError("invalid triage step")
        lines = event["lines"]
        if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
            raise ValueError("invalid triage lines")
        # Legacy triage framing is trusted only on the private workflow channel.
        return triage_frame(step, title, lines, french=event.get("language") == "fr", compact_prompt=compact_prompt,
                            prompt_only=prompt_only)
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


class WorkflowDisplay:
    """Persistent step states and permanent, untruncated scrollback logs."""
    STATES = {"pending", "running", "waiting", "ok", "deferred", "skipped", "partial", "failed", "cancelled"}

    def __init__(self, names, console):
        from time import monotonic
        if not isinstance(names, list) or not 1 <= len(names) <= 30:
            raise ValueError("invalid workflow steps")
        self.names = [string(name) for name in names]
        self.states = ["pending"] * len(names)
        self.active = 1
        self.states[0] = "running"
        self.pending_logs = []
        self.summary = []
        self.detail = ""
        self.extra = None
        self.compact_progress = False
        self.selection_snapshot = None
        self.console = console
        self.started = monotonic()

    def frame(self, *, final=False, show_elapsed=True):
        from time import monotonic
        from vigil.progress import duration
        from rich.panel import Panel
        from rich.box import ROUNDED
        labels = {"pending": "[ — ]", "running": "[RUN]", "ok": "[OK]",
                  "waiting": "[WAIT]", "deferred": phrase("[DIFFÉRÉ]", "[DEFERRED]"), "skipped": "[SKIP]", "partial": "[!]",
                  "failed": "[FAIL]", "cancelled": "[CANCEL]"}
        colors = {"pending": "grey70", "running": "bold cyan", "ok": "green",
                  "waiting": "bold yellow", "deferred": "yellow", "skipped": "grey70", "partial": "yellow",
                  "failed": "bold red", "cancelled": "yellow"}
        lines = []
        for i, (name, state) in enumerate(zip(self.names, self.states), 1):
            row = Text(f"{i:02} · ", style="grey70")
            row.append(labels[state], style=colors[state])
            row.append(" " + name, style={"running":"bold cyan","waiting":"bold yellow","pending":"grey70"}.get(state,"white"))
            if final or not self.compact_progress or i == self.active:
                lines.append(row)
        done = sum(state not in {"pending", "running", "waiting"} for state in self.states)
        lines.append(Text(phrase("Étapes traitées", "Steps processed") +
                          f" : {done}/{len(self.names)}" +
                          (" · " + phrase("Durée", "Elapsed") + " : " + duration(monotonic()-self.started) if show_elapsed else ""),
                          style="cyan"))
        if self.detail and not final:
            lines.append(Text(self.detail, style="cyan"))
        panel = Panel(Group(*lines), title=phrase("VIGIL / AVANCEMENT GLOBAL", "VIGIL / OVERALL PROGRESS"),
                     title_align="left", border_style="cyan", box=ROUNDED)
        if final:
            return Group(*lines)
        return Group(self.extra, panel) if self.extra is not None else panel

    def log(self, index, lines):
        from rich.panel import Panel
        from rich.box import ROUNDED

        # Shell fallback can emit its own box. Keep the text inside the
        # workflow log panel, while standalone diagnostics remain literal.
        body = []
        inside = False
        for message in lines:
            for line in message.split("\n"):
                line = Text.from_ansi(line).plain
                if re.fullmatch(r"┌[─]+(?:┐)?", line):
                    inside = True
                elif inside and re.fullmatch(r"└[─]+(?:┘)?", line):
                    inside = False
                else:
                    body.append(Text(safe(line.removeprefix("│ ") if inside else line), style="grey70"))
        if body:
            self.console.print(Panel(Group(*body),
                                     title=phrase("Logs — étape", "Logs — step") +
                                           f" {index:02} · {self.names[index-1]}",
                                     title_align="left", border_style="grey50", box=ROUNDED))

    def flush_logs(self):
        if self.pending_logs:
            self.log(self.active, self.pending_logs)
            self.pending_logs = []

    def output(self, lines):
        if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
            raise ValueError("invalid workflow output")
        self.pending_logs.extend(lines)
        if len(self.pending_logs) >= 20 or any(re.search(r"❌|⚠|🚨|\b(?:error|failed|erreur|échec|refusé)\b", line, re.I) for line in lines):
            self.flush_logs()

    def step(self, event):
        index = event.get("index")
        state = event.get("state")
        if type(index) is not int or not 1 <= index <= len(self.names) or state not in self.STATES:
            raise ValueError("invalid workflow step")
        if self.active != index or state != "running":
            self.flush_logs()
        self.states[index-1] = state
        self.active = index
        self.detail = string(event.get("detail", ""))
        self.extra = None
        self.compact_progress = False
        lines = event.get("lines", [])
        if lines:
            self.output(lines)


def serve(source, console, *, live_factory=Live, acknowledge=None):
    """One Live instance for a sequence; explicit release before input/notices.

    EOF preserves the last frame. A release commits the current frame to the
    scrollback and suspends the live owner before external terminal writes.
    """
    live = None
    workflow = None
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
            # Internal heartbeat from the socket listener, not a client event.
            # Rebuild the clock without changing step state or acknowledging.
            if line is None:
                if workflow is not None and live is not None:
                    current = workflow.frame()
                    live.update(current, refresh=True)
                continue
            try:
                if len(line) > MAX_EVENT:
                    raise ValueError("event too large")
                event = json.loads(line)
                if isinstance(event, dict) and event.get("version") == 1:
                    kind = event.get("type")
                    handled = True
                    if kind == "workflow-start":
                        if workflow is not None:
                            workflow.flush_logs()
                        workflow = WorkflowDisplay(event["steps"], console)
                        current = workflow.frame()
                    elif kind == "workflow-step" and workflow is not None:
                        workflow.step(event)
                        current = workflow.frame()
                    elif kind == "workflow-log" and workflow is not None:
                        index = event.get("index", workflow.active)
                        if type(index) is not int or not 1 <= index <= len(workflow.names):
                            raise ValueError("invalid log step")
                        if index == workflow.active:
                            workflow.output(event.get("lines", []))
                        else:
                            workflow.flush_logs()
                            lines = event.get("lines", [])
                            if not isinstance(lines, list) or not all(isinstance(item, str) for item in lines):
                                raise ValueError("invalid workflow logs")
                            workflow.log(index, lines)
                        if acknowledge is not None:
                            acknowledge("OK")
                        continue
                    elif kind == "workflow-output" and workflow is not None:
                        workflow.output(event.get("lines", []))
                        if acknowledge is not None:
                            acknowledge("OK")
                        continue
                    elif kind == "workflow-prompt" and workflow is not None:
                        from rich.panel import Panel
                        workflow.flush_logs()
                        workflow.states[workflow.active-1] = "waiting"
                        prompt = Text(string(event.get("prompt", "")), style="bold bright_yellow")
                        prompt.append(string(event.get("answer", "")), style="bold bright_yellow")
                        prompt.append(" ▌", style="bold blink bright_yellow")
                        workflow.extra = Panel(prompt, title=phrase("ACTION REQUISE", "ACTION REQUIRED"),
                                               border_style="bright_yellow", padding=(0, 1))
                        workflow.compact_progress = False
                        if console.is_terminal and len(console.render_lines(workflow.frame())) >= console.height:
                            workflow.compact_progress = True
                        current = workflow.frame()
                    elif kind == "workflow-summary" and workflow is not None:
                        workflow.summary = rows(event.get("rows", []))
                        current = workflow.frame()
                    elif kind == "workflow-end" and workflow is not None:
                        workflow.flush_logs()
                        code = event.get("code")
                        if type(code) is not int:
                            raise ValueError("invalid workflow exit code")
                        for i, state in enumerate(workflow.states):
                            if state in {"running", "waiting"}:
                                workflow.states[i] = "cancelled" if code in {130, -2} else "failed" if code else "partial"
                        status = phrase("Terminé", "Completed") if code == 0 and all(state in {"ok", "deferred", "skipped"} for state in workflow.states) else phrase("Incomplet ou interrompu", "Incomplete or interrupted")
                        if code in {130, -2}:
                            status = phrase("Annulé", "Cancelled")
                        elif "cancelled" in workflow.states:
                            status = phrase("Annulé", "Cancelled")
                        workflow.extra = None
                        current = operation_frame(phrase("VIGIL / BILAN FINAL", "VIGIL / FINAL SUMMARY"),
                            Group(key_values([(phrase("Résultat", "Result"), status), (phrase("Code de sortie", "Exit code"), code)]),
                                  workflow.frame(final=True),
                                  key_values(workflow.summary) if workflow.summary else Text("")))
                        workflow = None
                    elif kind == "workflow-finish" and workflow is not None:
                        workflow.flush_logs()
                        current = operation_frame(string(event.get("title", "VIGIL")), key_values(rows(event.get("rows", []))))
                        workflow = None
                    elif workflow is not None and kind in {"triage", "activity", "rendered", "result"}:
                        if kind == "triage":
                            workflow.flush_logs()
                            # Explicit producer steps determine completion; triage frames
                            # only supply active prompts and details.
                            prompt = event.get("step") in {"1/7", "2/7", "5/7", "storage-confirmation", "confirmation", "destination"}
                            if workflow.active is not None and workflow.states[workflow.active-1] in {"running", "waiting"}:
                                workflow.states[workflow.active-1] = "waiting" if prompt else "running"
                            workflow.extra = event_frame(event, compact_prompt=True)
                            workflow.compact_progress = False
                            if prompt and console.is_terminal and len(console.render_lines(workflow.frame())) >= console.height:
                                # Keep the complete inventory above Live rather than
                                # cropping the prompt or the bottom progress panel.
                                snapshot = tuple(line for line in event["lines"] if not
                                                 line.startswith(("Votre choix ›", "Your choice ›")))
                                if snapshot != workflow.selection_snapshot:
                                    console.print(event_frame({**event, "lines": list(snapshot)}))
                                    workflow.selection_snapshot = snapshot
                                workflow.extra = event_frame(event, compact_prompt=True, prompt_only=True)
                                workflow.compact_progress = True
                        else:
                            workflow.extra = event_frame(event)
                            workflow.compact_progress = False
                            if console.is_terminal and len(console.render_lines(workflow.frame())) >= console.height:
                                workflow.compact_progress = True
                        current = workflow.frame()
                    else:
                        handled = False
                    if handled:
                        if live is None:
                            live = live_factory(current, console=console, auto_refresh=False, transient=False,
                                                redirect_stdout=False, redirect_stderr=False)
                            live.start(refresh=True)
                        else:
                            live.update(current, refresh=True)
                        if acknowledge is not None:
                            acknowledge("OK")
                        continue
                if isinstance(event, dict) and event.get("version") == 1 and event.get("type") in {"release", "erase"}:
                    if workflow is not None:
                        workflow.flush_logs()
                        workflow.extra = None
                        if live is not None:
                            live.update(workflow.frame(), refresh=True)
                        if acknowledge is not None:
                            acknowledge("OK")
                        continue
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
                    if workflow is not None:
                        if workflow.active is not None:
                            workflow.output([message])
                        else:
                            console.print(Text(message))
                        if acknowledge is not None:
                            acknowledge("OK")
                        continue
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
        if workflow is not None:
            workflow.flush_logs()
        if live is not None:
            live.stop()


def serve_socket(path, console):
    """One workflow-owned listener, local private directory, synchronous ACK."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(path)
        os.chmod(path, 0o600)
        listener.listen(8)
        connection = None
        listener.settimeout(1.0)

        def events():
            nonlocal connection
            from time import monotonic
            next_tick = monotonic() + 1.0
            while True:
                # A continuous stream of logs must not starve the clock either.
                now = monotonic()
                if now >= next_tick:
                    yield None
                    next_tick = now + 1.0
                listener.settimeout(max(0.01, next_tick - monotonic()))
                try:
                    connection, _ = listener.accept()
                except socket.timeout:
                    continue
                with connection:
                    connection.settimeout(3)
                    try:
                        with connection.makefile("r", encoding="utf-8") as incoming:
                            line = incoming.readline(MAX_EVENT + 1)
                    except (OSError, UnicodeError):
                        continue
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
        # The operation owns Ctrl+C and emits its final cancellation event.
        signal.signal(signal.SIGINT, signal.SIG_IGN)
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
