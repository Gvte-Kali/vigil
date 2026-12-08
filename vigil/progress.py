"""Shared terminal activity renderer; an activity heartbeat is not proof of progress."""
from collections import deque
import json
import math
import os
import sys
import shutil
import unicodedata
import threading
import time


def duration(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


def safe(text):
    return "".join(c if not unicodedata.category(c).startswith("C")
                   else repr(c)[1:-1] for c in str(text))


def embedded_progress():
    return os.environ.get("VIGIL_EMBEDDED_TERMINAL") == "1"


def interactive(stream):
    return stream.isatty() and os.environ.get("TERM") != "dumb"


class RecentRate:
    """Rate from observed units over a bounded time window."""
    def __init__(self, *, window=15, clock=time.monotonic):
        self.window, self.clock = window, clock
        self.samples = deque([(clock(), 0)])
        self.latest = self.samples[0]
        self.lock = threading.Lock()

    def observe(self, units):
        now = self.clock()
        with self.lock:
            if units <= self.latest[1]:
                return
            self.latest = (now, units)
            if now - self.samples[-1][0] >= 1:
                self.samples.append(self.latest)
                self._prune(now)

    def _prune(self, now):
        while len(self.samples) > 1 and self.samples[1][0] <= now - self.window:
            self.samples.popleft()

    def rate(self):
        now = self.clock()
        with self.lock:
            self._prune(now)
            start, first = self.samples[0]
            last, current = self.latest
            if current == first or now - start < 1 or now - last >= self.window:
                return None
            return (current - first) / (now - start)


def emit_progress(stream, label, *, percent=None, detail="", done=False, status=None):
    payload = {"stage": label, "percent": percent, "detail": detail, "done": done}
    if status is not None:
        payload["status"] = status
    print("\x1eVIGIL_PROGRESS " + json.dumps(payload, ensure_ascii=False), file=stream, flush=True)


class LiveActivity:
    """Indeterminate progress on stderr; safe for machine-readable stdout."""
    def __init__(self, stage, *, stream=None, interval=0.5, tty=None, embedded=None,
                 formatter=None, clock=time.monotonic, plain=False, dashboard=None, quiet_success=False):
        self.stage = stage
        self.stream = sys.stderr if stream is None else stream
        self.interval = interval
        self.embedded = embedded_progress() if embedded is None else embedded
        self.tty = interactive(self.stream) if tty is None else tty
        self.formatter = formatter
        self.dashboard = dashboard
        self.quiet_success = quiet_success
        self.remote = False
        self.remote_send = None
        self.remote_render = None
        if not self.embedded and os.environ.get("VIGIL_RENDER_SOCKET") and os.environ.get("VIGIL_SCAN_VERBOSE") != "1":
            try:
                if __package__:
                    from vigil.render_client import send, send_renderable
                else:
                    from render_client import send, send_renderable
                self.remote = True
                self.remote_send, self.remote_render = send, send_renderable
            except ImportError:
                pass
        if dashboard is None and os.environ.get("VIGIL_VISUAL_PANELS") == "1" and os.environ.get("VIGIL_SCAN_VERBOSE") != "1" and (self.tty or self.remote) and not self.embedded:
            try:
                if __package__:
                    from .terminal_panels import activity_dashboard
                else:
                    from terminal_panels import activity_dashboard
                self.dashboard = activity_dashboard("VIGIL / " + str(stage).upper())
            except ImportError:
                pass
        self.live = None
        self.clock = clock
        self.plain = plain
        self.output_lock = threading.Lock()
        self.drawn = False
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.state = ("Starting", 0)
        self.thread = None
        self.result = None
        self.waiting = False
        try:
            start = float(os.environ["VIGIL_WORKFLOW_STARTED"])
            self.workflow_started = start if math.isfinite(start) else None
        except (KeyError, ValueError):
            self.workflow_started = None

    def update(self, label, count=0):
        with self.lock:
            self.state = label, count

    def set_state(self, *values):
        with self.lock:
            self.state = values

    def outcome(self, status, detail="", *, percent=None):
        if status not in {"Completed", "Partial", "Failed", "Cancelled"}:
            raise ValueError(f"Unknown activity outcome: {status}")
        self.result = (status, detail, percent)

    def __enter__(self):
        self.started = self.clock()
        if self.dashboard is not None and self.tty and not self.embedded and not self.remote:
            try:
                from rich.console import Console
                from rich.live import Live
                console = Console(file=self.stream, force_terminal=True,
                                  color_system=None if "NO_COLOR" in os.environ else "auto",
                                  highlight=False, markup=False)
                self.live = Live(console=console, auto_refresh=False, transient=True,
                                 redirect_stdout=False, redirect_stderr=False)
                self.live.start()
            except ImportError:
                self.live = None
        if self.tty or self.embedded or self.plain or self.remote:
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()
        return self

    def frame(self, tick):
        with self.lock:
            state = self.state
        elapsed = self.clock() - self.started
        dots = "." * (1 + tick % 3)
        if self.formatter:
            percent, detail = self.formatter(state, elapsed, dots)
        else:
            label, count = state
            percent = None
            fr = os.environ.get("VIGIL_LANG") == "fr"
            detail = f"{label}{dots} | {'fichiers parcourus' if fr else 'files visited'} {count} | {'durée' if fr else 'elapsed'} {duration(elapsed)}"
        if self.workflow_started is not None:
            detail = f"Total {duration(self.clock() - self.workflow_started)} | {detail}"
        with self.output_lock:
            if self.embedded:
                emit_progress(self.stream, self.stage, percent=percent, detail=safe(detail),
                              status="Waiting" if self.waiting else "Running")
            elif self.remote:
                if self.dashboard is not None:
                    sent = self.remote_render(self.dashboard(state, elapsed, dots, percent, detail))
                else:
                    sent = self.remote_send({"type": "activity", "title": "VIGIL / " + str(self.stage).upper(), "percent": percent, "detail": detail})
                if not sent:
                    self.remote = False
                    self.stream.write(safe(detail) + "\n")
            elif self.live is not None:
                self.live.update(self.dashboard(state, elapsed, dots, percent, detail), refresh=True)
            elif self.tty:
                width = max(1, shutil.get_terminal_size((100, 24)).columns - 1)
                text = safe(detail)[:width]
                if "NO_COLOR" not in os.environ:
                    text = "\x1b[96m" + text + "\x1b[0m"
                self.stream.write("\r\x1b[2K" + text)
                self.drawn = True
            elif self.plain:
                self.stream.write(safe(detail) + "\n")
            self.stream.flush()

    def message(self, text):
        with self.output_lock:
            if self.remote and self.remote_send({"type": "notice", "text": safe(text)}):
                return
            if self.live is not None:
                from rich.text import Text
                self.live.console.print(Text(safe(text)))
                return
            if self.drawn:
                self.stream.write("\r\x1b[2K")
                self.drawn = False
            self.stream.write(safe(text) + "\n")
            self.stream.flush()

    def _run(self):
        tick = 0
        while not self.stop.is_set():
            self.frame(tick)
            tick += 1
            self.stop.wait(self.interval)

    def __exit__(self, exc_type, exc, tb):
        self.stop.set()
        if self.thread is not None:
            self.thread.join()
        if exc_type is not None and not (isinstance(exc, SystemExit) and exc.code in {None, 0}):
            cancelled = isinstance(exc, KeyboardInterrupt) or isinstance(exc, SystemExit) and exc.code in {130, 143}
            self.result = ("Cancelled" if cancelled else "Failed", "", None)
        had_live = self.live is not None
        if self.live is not None:
            self.live.stop()
            self.live = None
        if self.result and (self.tty or self.embedded or self.remote):
            status, detail, percent = self.result
            label = {"Completed": "Terminé", "Partial": "Partiel", "Failed": "Échec", "Cancelled": "Annulé"}.get(status, status) if os.environ.get("VIGIL_LANG") == "fr" else status
            elapsed_label = "durée" if os.environ.get("VIGIL_LANG") == "fr" else "elapsed"
            text = f"{self.stage} · {label} | {elapsed_label} {duration(self.clock() - self.started)}"
            if detail:
                text += " | " + detail
            if self.embedded:
                emit_progress(self.stream, self.stage, detail=safe(text), done=True, status=status, percent=percent)
            elif not (self.quiet_success and had_live and status == "Completed"):
                self.message(text)
        if self.drawn:
            self.stream.write("\n")
            self.stream.flush()
        return False


def progress_bar(processed, total):
    filled = max(0, min(10, processed * 10 // total)) if total else 10
    return "█" * filled + "░" * (10 - filled)


class TransferProgress:
    def __init__(self, label, total, human_size, *, stream=None, dashboard=None, quiet_success=False, context=None):
        self.context = context
        self.human_size = human_size
        self.label = label
        self.total = total
        self.start = self.last = time.monotonic()
        self.stream = sys.stdout if stream is None else stream
        self.dashboard = dashboard
        self.quiet_success = quiet_success
        self.tty = interactive(self.stream)
        self.drawn = False
        self.embedded = embedded_progress()
        self.activity = None
        self.transferred = 0
        if self.embedded:
            emit_progress(self.stream, self.label, percent=0)

    def __enter__(self):
        remote = bool(os.environ.get("VIGIL_RAW_WORKFLOW") == "1" and os.environ.get("VIGIL_RENDER_SOCKET"))
        if self.tty or self.embedded or remote:
            self.samples = RecentRate()

            def format_frame(state, elapsed, dots):
                done, = state
                rate = self.samples.rate()
                percent = min(99.9, (done * 1000 // self.total) / 10) if self.total else None
                label = f"{self.label}{dots}"
                if percent is not None:
                    label += f" [{progress_bar(done, self.total)}] {percent:.1f} %"
                eta = "~" + duration((self.total - done) / rate) if rate and done < self.total else "unknown"
                speed = self.human_size(rate) + "/s" if rate else "unknown"
                return percent, (f"{label} | {self.human_size(done)} / {self.human_size(self.total)}"
                                 f" | elapsed {duration(elapsed)} | rate {speed} | ETA {eta}")

            dashboard = self.dashboard
            if (not self.embedded and (self.tty or remote) and os.environ.get("VIGIL_SCAN_VERBOSE") != "1"
                    and (dashboard is not None or os.environ.get("VIGIL_VISUAL_PANELS") == "1")):
                try:
                    from vigil.terminal_panels import transfer_dashboard
                    dashboard = transfer_dashboard("VIGIL / " + self.label.upper(), self.label,
                                                  self.total, self.human_size, self.samples.rate,
                                                  context=self.context)
                except ImportError:
                    pass
            self.activity = LiveActivity(self.label, stream=self.stream, tty=self.tty,
                                         embedded=self.embedded, formatter=format_frame, dashboard=dashboard,
                                         quiet_success=self.quiet_success)
            self.activity.set_state(0)
            self.activity.__enter__()
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.activity is not None:
            if exc_type is None:
                self.activity.outcome("Completed" if self.transferred == self.total else "Partial",
                                      f"{self.human_size(self.transferred)} / {self.human_size(self.total)}",
                                      percent=100 if self.transferred == self.total else None)
            self.activity.__exit__(exc_type, exc, tb)
        else:
            self.finish()
        return False

    def update(self, processed):
        self.transferred = processed
        if self.activity is not None:
            self.samples.observe(processed)
            self.activity.set_state(processed)
            return
        now = time.monotonic()
        complete = processed == self.total
        if not complete and now - self.last < (0.25 if self.tty else 5):
            return
        self.last = now
        percent = (processed * 1000 // self.total) / 10 if self.total else 100.0
        volume = f"{self.human_size(processed)} / {self.human_size(self.total)}"
        if self.embedded:
            emit_progress(self.stream, self.label, percent=percent, detail=volume, done=complete)
            return
        bar = ""
        if self.tty and shutil.get_terminal_size((80, 24)).columns >= 58:
            cells = progress_bar(processed, self.total)
            if "NO_COLOR" not in os.environ:
                cells = "\033[92m" + cells + "\033[96m"
            bar = " [" + cells + "]"
        text = f"{self.label}{bar} {percent:.1f} % · {volume}"
        elapsed = now - self.start
        if elapsed >= 3 and processed > 0:
            rate = processed / elapsed
            throughput = f" · {self.human_size(rate)}/s"
            if self.tty and not complete:
                throughput += f" · reste ≈ {duration((self.total - processed) / rate)}"
            if not self.tty or len(text + throughput) < shutil.get_terminal_size((80, 24)).columns:
                text += throughput
        if complete and not self.tty:
            text += f" ({processed}/{self.total} octets)"
        self.drawn = self.tty and not complete
        print(("\r\033[2K" if self.tty else "") + (("\x1b[96m" + text + "\x1b[0m") if self.tty and "NO_COLOR" not in os.environ else text), file=self.stream,
              end="" if self.drawn else "\n", flush=True)

    def finish(self):
        if self.drawn:
            print(file=self.stream, flush=True)


def main():
    """Run a census subprocess while keeping its output and diagnostics separate."""
    import argparse
    import signal
    import subprocess

    def terminate(signum, _frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, terminate)
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--quiet-success", action="store_true")
    parser.add_argument("label")
    parser.add_argument("error_log")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    with open(args.error_log, "wb") as errors:
        with LiveActivity(args.label, quiet_success=args.quiet_success, formatter=lambda state, elapsed, dots: (
                None, f"{args.label}{dots} | {'durée' if os.environ.get('VIGIL_LANG') == 'fr' else 'elapsed'} {duration(elapsed)}")) as activity:
            try:
                child = subprocess.Popen(args.command, stderr=errors)
                try:
                    code = child.wait()
                except BaseException:
                    child.kill()
                    child.wait()
                    raise
            except OSError as error:
                errors.write((str(error) + "\n").encode())
                code = 2
            status = "Completed" if code == 0 else "Partial" if code == 1 else "Cancelled" if code < 0 else "Failed"
            activity.outcome(status)
    return 128 - code if code < 0 else code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
