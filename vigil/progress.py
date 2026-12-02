"""Shared terminal activity renderer; an activity heartbeat is not proof of progress."""
import json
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


def emit_progress(stream, label, *, percent=None, detail="", done=False):
    payload = {"stage": label, "percent": percent, "detail": detail, "done": done}
    print("\x1eVIGIL_PROGRESS " + json.dumps(payload, ensure_ascii=False), file=stream, flush=True)


class LiveActivity:
    """Indeterminate progress on stderr; safe for machine-readable stdout."""
    def __init__(self, stage, *, stream=None, interval=0.5, tty=None, embedded=None,
                 formatter=None, clock=time.monotonic, plain=False):
        self.stage = stage
        self.stream = sys.stderr if stream is None else stream
        self.interval = interval
        self.embedded = embedded_progress() if embedded is None else embedded
        self.tty = interactive(self.stream) if tty is None else tty
        self.formatter = formatter
        self.clock = clock
        self.plain = plain
        self.output_lock = threading.Lock()
        self.drawn = False
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.state = ("Starting", 0)
        self.thread = None

    def update(self, label, count=0):
        with self.lock:
            self.state = label, count

    def set_state(self, *values):
        with self.lock:
            self.state = values

    def __enter__(self):
        self.started = self.clock()
        if self.tty or self.embedded or self.plain:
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
            detail = f"{label}{dots} | files visited {count} | elapsed {duration(elapsed)}"
        with self.output_lock:
            if self.embedded:
                emit_progress(self.stream, self.stage, percent=percent, detail=safe(detail))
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
        if self.drawn:
            self.stream.write("\n")
            self.stream.flush()
        return False
