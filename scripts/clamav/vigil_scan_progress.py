#!/usr/bin/env python3
"""Stream ClamAV logs unchanged; refresh activity independently of engine output."""
import argparse
import json
import os
import queue
import stat
import sys
import threading
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from vigil.progress import LiveActivity, duration, safe


def monitor(source, log, total, output, *, tty=False, embedded=False, interval=0.5):
    events = queue.Queue(maxsize=256)
    def reader():
        try:
            for raw in source:
                events.put(("line", raw))
        except Exception as exc:
            events.put(("error", exc))
        finally:
            events.put(("end", None))
    threading.Thread(target=reader, daemon=True).start()
    last = time.monotonic()
    done = infected = encrypted = 0
    failed = False

    def format_frame(state, elapsed, dots):
        completed, alerts, locked, last_output = state
        quiet = time.monotonic() - last_output
        pct = min(99, completed * 100 // total) if total else None
        eta = duration(elapsed * (total - completed) / completed) if 0 < completed < total and quiet < 15 else "unknown"
        label = "Scanning" if quiet < 15 else "Waiting for engine output" if quiet < 60 else "Long-running analysis"
        return pct, (f"{label}{dots} | {completed}/{total or '?'} results | alerts {alerts} | "
                     f"encrypted {locked} | elapsed {duration(elapsed)} | ETA {eta} | silence {int(quiet)}s")

    activity = LiveActivity("clamav", stream=output, tty=tty, embedded=embedded,
                            interval=interval, formatter=format_frame)
    activity.set_state(done, infected, encrypted, last)
    with activity:
        while True:
            kind, value = events.get()
            if kind == "end":
                break
            if kind == "error":
                failed = True
                activity.message("ClamAV output read failed: " + str(value))
                continue
            log.write(value)
            log.flush()
            last = time.monotonic()
            line = value.decode("utf-8", "backslashreplace").rstrip("\r\n").replace("\a", "")
            if line.endswith(": OK"):
                done += 1
            elif line.endswith(" FOUND"):
                done += 1
                if "Heuristics.Encrypted." in line:
                    encrypted += 1
                else:
                    infected += 1
            activity.set_state(done, infected, encrypted, last)
            if not (line.endswith(": OK") and (tty or embedded)):
                activity.message(line)
    if tty or embedded:
        activity.message(f"Engine output closed | {done} results | elapsed {duration(time.monotonic()-activity.started)}")
    return 2 if failed else 0


def count_files(root):
    count = 0
    root_dev = os.stat(root, follow_symlinks=False).st_dev
    def fail(error):
        raise error
    for folder, dirs, names in os.walk(root, followlinks=False, onerror=fail):
        dirs[:] = [name for name in dirs if (info := os.stat(os.path.join(folder, name), follow_symlinks=False)).st_dev == root_dev and stat.S_ISDIR(info.st_mode)]
        for name in names:
            info = os.stat(os.path.join(folder, name), follow_symlinks=False)
            if info.st_dev == root_dev and stat.S_ISREG(info.st_mode):
                count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count")
    parser.add_argument("log", nargs="?")
    parser.add_argument("total", nargs="?", type=int, default=0)
    parser.add_argument("tty", nargs="?", type=int, default=0)
    args = parser.parse_args()
    if args.count:
        try:
            with LiveActivity("inventory", formatter=lambda state, elapsed, dots:
                              (None, "Enumerating files" + dots + " | elapsed " + duration(elapsed))):
                print(count_files(args.count))
            return 0
        except OSError as exc:
            print(safe(str(exc)), file=sys.stderr)
            return 2
    with open(args.log, "ab") as log:
        return monitor(sys.stdin.buffer, log, args.total, sys.stdout, tty=bool(args.tty),
                       embedded=os.environ.get("VIGIL_EMBEDDED_TERMINAL") == "1")


if __name__ == "__main__":
    sys.exit(main())
