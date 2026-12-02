"""Shared terminal activity renderer; an activity heartbeat is not proof of progress."""
import json
import os
import sys
import threading
import time


def duration(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


class LiveActivity:
    """Indeterminate progress on stderr; safe for machine-readable stdout."""
    def __init__(self, stage, *, stream=None, interval=0.5):
        self.stage = stage
        self.stream = sys.stderr if stream is None else stream
        self.interval = interval
        self.embedded = os.environ.get("VIGIL_EMBEDDED_TERMINAL") == "1"
        self.tty = self.stream.isatty()
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.state = ("Starting", 0)
        self.thread = None

    def update(self, label, count=0):
        with self.lock:
            self.state = label, count

    def __enter__(self):
        self.started = time.monotonic()
        if self.tty or self.embedded:
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()
        return self

    def _run(self):
        tick = 0
        while not self.stop.is_set():
            with self.lock:
                label, count = self.state
            detail = f"{label}{'.' * (1 + tick % 3)} | files visited {count} | elapsed {duration(time.monotonic() - self.started)}"
            if self.embedded:
                self.stream.write("\x1eVIGIL_PROGRESS " + json.dumps(
                    {"stage": self.stage, "percent": 0, "detail": detail, "done": False}) + "\n")
            else:
                self.stream.write("\r" + detail.ljust(100))
            self.stream.flush()
            tick += 1
            self.stop.wait(self.interval)

    def __exit__(self, exc_type, exc, tb):
        self.stop.set()
        if self.thread is not None:
            self.thread.join()
            if self.tty and not self.embedded:
                self.stream.write("\n")
                self.stream.flush()
        return False
