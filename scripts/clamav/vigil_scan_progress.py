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
import unicodedata


def safe(text):
    return "".join(c if not unicodedata.category(c).startswith("C") else repr(c)[1:-1] for c in text)


def duration(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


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
    started = last = time.monotonic()
    next_frame = started
    done = infected = encrypted = tick = 0
    failed = False
    def render():
        nonlocal tick
        now = time.monotonic()
        elapsed = now - started
        quiet = now - last
        pct = min(99, done * 100 // total) if total else 0
        eta = duration(elapsed * (total - done) / done) if 0 < done < total and quiet < 15 else "unknown"
        activity = "Scanning" if quiet < 15 else "Waiting for engine output" if quiet < 60 else "Long-running analysis"
        detail = (f"{done}/{total or '?'} results | alerts {infected} | encrypted {encrypted} | "
                  f"elapsed {duration(elapsed)} | ETA {eta} | silence {int(quiet)}s | {activity}" + "." * (1 + tick % 3))
        tick += 1
        if embedded:
            output.write("\x1eVIGIL_PROGRESS " + json.dumps({"stage":"clamav","percent":pct,"detail":detail,"done":False}) + "\n")
        elif tty:
            output.write("\r\x1b[K" + detail)
        output.flush()
    while True:
        now = time.monotonic()
        if (tty or embedded) and now >= next_frame:
            render()
            next_frame = now + interval
        try:
            kind, value = events.get(timeout=max(0.01, next_frame - now) if tty or embedded else interval)
        except queue.Empty:
            continue
        if kind == "end":
            break
        if kind == "error":
            failed = True
            output.write("\nClamAV output read failed: " + safe(str(value)) + "\n")
            continue
        log.write(value)
        log.flush()
        last = time.monotonic()
        line = value.decode("utf-8", "backslashreplace").rstrip("\r\n").replace("\a","")
        if line.endswith(": OK"):
            done += 1
            if tty or embedded:
                continue
        elif line.endswith(" FOUND"):
            done += 1
            if "Heuristics.Encrypted." in line:
                encrypted += 1
            else:
                infected += 1
        if tty:
            output.write("\r\x1b[K")
        output.write(safe(line) + "\n")
        output.flush()
    if tty:
        output.write("\r\x1b[K")
    if tty or embedded:
        output.write(f"Engine output closed | {done} results | elapsed {duration(time.monotonic()-started)}\n")
    output.flush()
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
        stop = threading.Event()
        def heartbeat():
            tick = 0
            started = time.monotonic()
            while not stop.is_set():
                if sys.stderr.isatty() or os.environ.get("VIGIL_EMBEDDED_TERMINAL") == "1":
                    print("Enumerating files" + "." * (1 + tick % 3) +
                          " | elapsed " + duration(time.monotonic() - started), file=sys.stderr, flush=True)
                tick += 1
                stop.wait(1)
        thread = threading.Thread(target=heartbeat, daemon=True)
        thread.start()
        try:
            print(count_files(args.count))
            return 0
        except OSError as exc:
            print(safe(str(exc)), file=sys.stderr)
            return 2
        finally:
            stop.set()
            thread.join()
    with open(args.log, "ab") as log:
        return monitor(sys.stdin.buffer, log, args.total, sys.stdout, tty=bool(args.tty),
                       embedded=os.environ.get("VIGIL_EMBEDDED_TERMINAL") == "1")


if __name__ == "__main__":
    sys.exit(main())
