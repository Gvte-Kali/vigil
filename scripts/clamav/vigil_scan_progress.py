#!/usr/bin/env python3
"""Stream ClamAV logs unchanged; refresh activity independently of engine output."""
import argparse
import os
import queue
import stat
import sys
import threading
import time
from pathlib import Path
from collections import deque
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from vigil.av_correlation import clamav_detection
from vigil.progress import LiveActivity, RecentRate, duration, safe
from vigil.terminal_panels import scan_dashboard, ui, phrase


def monitor(source, log, total, output, *, tty=False, embedded=False, interval=0.5, offset=0, global_total=None, elapsed_offset=0, target_index=1, target_count=1):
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
    done = infected = encrypted = errors = 0
    failed = False
    expected = total if global_total is None else global_total
    rate = RecentRate()
    last_path = ""
    recent_events = deque(maxlen=4)
    event_lock = threading.Lock()

    def snapshot_events():
        with event_lock:
            return tuple(recent_events)
    verbose = os.environ.get("VIGIL_SCAN_VERBOSE") == "1"
    context = [(key, ui(os.environ.get(env) or "Not recorded") if key == "Profile" else os.environ.get(env) or ui("Not recorded")) for key, env in (
        ("Operator", "VIGIL_ACTIVE_USER"), ("Case", "VIGIL_LEGACY_PROJECT"),
        ("Profile", "VIGIL_SCAN_PROFILE"), ("Target", "VIGIL_SCAN_TARGET"),
        ("Engine", "VIGIL_SCAN_ENGINE"), ("Signatures", "VIGIL_SCAN_SIGNATURES"), ("Options", "VIGIL_SCAN_OPTIONS")) if os.environ.get(env) or key in {"Operator", "Case", "Profile", "Target"}]

    def format_frame(state, elapsed, dots):
        completed, alerts, locked, errors, last_output, latest = state
        quiet = time.monotonic() - last_output
        cumulative = offset + completed
        pct = min(99, cumulative * 100 // expected) if expected > 0 else None
        global_elapsed = elapsed + elapsed_offset
        recent = rate.rate()
        eta = "~" + duration((expected - cumulative) / recent) if recent and 0 < cumulative < expected and quiet < 15 else "unknown"
        activity.waiting = quiet >= 15
        label = phrase("Analyse" if quiet < 15 else "Attente", "Scanning" if quiet < 15 else "Waiting")
        if os.environ.get("VIGIL_LANG") == "fr":
            return pct, (f"{label}{dots} | cible {target_index}/{target_count} | {cumulative}/{expected if expected >= 0 else '?'} résultats | "
                         f"durée {duration(global_elapsed)} | reste {eta if eta != 'unknown' else 'inconnu'} | alertes {alerts} | chiffrés {locked} | erreurs {errors} | "
                         f"silence {int(quiet)}s | dernier résultat {latest!r}")
        if tty and not embedded:
            name = safe(os.path.basename(latest)) or "—"
            return pct, (f"{target_index}/{target_count} {label}{dots} {cumulative}/{expected if expected >= 0 else '?'} "
                         f"{duration(global_elapsed)} | last {name[:24]} | ETA {eta} "
                         f"| alerts {alerts} | encrypted {locked} | errors {errors}")
        return pct, (f"{label}{dots} | target {target_index}/{target_count} | {cumulative}/{expected if expected >= 0 else '?'} global results | "
                     f"local {completed}/{total if total >= 0 else '?'} | elapsed {duration(global_elapsed)} | ETA {eta} | alerts {alerts} "
                     f"| encrypted {locked} | errors {errors} | silence {int(quiet)}s | last result {latest!r}")


    activity = LiveActivity("clamav", stream=output, tty=tty, embedded=embedded,
                            interval=interval, formatter=format_frame,
                            dashboard=None if verbose else lambda state, elapsed, dots, percent, detail:
                            scan_dashboard(state, elapsed, dots, percent, detail, total=total,
                                           offset=offset, expected=expected, target_index=target_index,
                                           target_count=target_count, elapsed_offset=elapsed_offset,
                                           rate=rate, context=context, events=snapshot_events()))
    activity.set_state(done, infected, encrypted, errors, last, last_path)
    with activity:
        while True:
            kind, value = events.get()
            if kind == "end":
                break
            if kind == "error":
                failed = True
                activity.outcome("Failed", "ClamAV output could not be read")
                activity.message("ClamAV output read failed: " + str(value))
                continue
            log.write(value)
            log.flush()
            last = time.monotonic()
            line = value.decode("utf-8", "backslashreplace").removesuffix("\n").removesuffix("\r")
            detection = clamav_detection(line)
            ok = line.endswith(": OK")
            if ok or detection:
                path, signature = detection or (line[:-4], "")
                done += 1
                last_path = path
                if signature.startswith("Heuristics.Encrypted."):
                    encrypted += 1
                elif signature:
                    infected += 1
                rate.observe(done)
            elif line.endswith(" ERROR") or line.upper().startswith(("ERROR:", "LIBCLAMAV ERROR:")):
                errors += 1
            activity.set_state(done, infected, encrypted, errors, last, last_path)
            notable = line.endswith((" FOUND", " ERROR")) or line.upper().startswith(
                ("WARNING:", "ERROR:", "LIBCLAMAV WARNING:", "LIBCLAMAV ERROR:"))
            if notable:
                with event_lock:
                    recent_events.append(line)
            if verbose or not (tty or embedded or activity.remote) or notable or (not ok and activity.live is None and not activity.remote):
                activity.message(line)
    if tty or embedded or activity.remote:
        activity.message(phrase(f"Sortie moteur terminée | {done} résultats | durée {duration(time.monotonic()-activity.started)}", f"Engine output closed | {done} results | elapsed {duration(time.monotonic()-activity.started)}"))
    return 2 if failed else 0


def inventory(root, *, check_access=False):
    count = 0
    readable = True
    def fail(error):
        raise error
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        root_dev = os.fstat(root_fd).st_dev
        for _, dirs, names, directory in os.fwalk(".", dir_fd=root_fd, onerror=fail):
            if check_access and not os.access(".", os.R_OK | os.X_OK, dir_fd=directory):
                readable = False
            dirs[:] = [name for name in dirs if (
                info := os.stat(name, dir_fd=directory, follow_symlinks=False)
            ).st_dev == root_dev and stat.S_ISDIR(info.st_mode)]
            for name in names:
                info = os.stat(name, dir_fd=directory, follow_symlinks=False)
                if info.st_dev == root_dev and stat.S_ISREG(info.st_mode):
                    count += 1
                    if check_access and not os.access(name, os.R_OK, dir_fd=directory, follow_symlinks=False):
                        readable = False
    finally:
        os.close(root_fd)
    return count, readable


def count_files(root):
    return inventory(root)[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count")
    parser.add_argument("--check-access", action="store_true")
    parser.add_argument("log", nargs="?")
    parser.add_argument("total", nargs="?", type=int, default=0)
    parser.add_argument("tty", nargs="?", type=int, default=0)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--global-total", type=int)
    parser.add_argument("--elapsed", type=int, default=0)
    parser.add_argument("--target-index", type=int, default=1)
    parser.add_argument("--target-count", type=int, default=1)
    args = parser.parse_args()
    if args.count:
        try:
            with LiveActivity("inventory", formatter=lambda state, elapsed, dots:
                              (None, phrase("Recensement des fichiers", "Enumerating files") + dots + phrase(" | durée ", " | elapsed ") + duration(elapsed))):
                count, readable = inventory(args.count, check_access=args.check_access)
                print(f"{count} {int(readable)}" if args.check_access else count)
            return 0
        except OSError as exc:
            print(safe(str(exc)), file=sys.stderr)
            return 2
    with open(args.log, "ab") as log:
        return monitor(sys.stdin.buffer, log, args.total, sys.stdout, tty=bool(args.tty),
                       embedded=os.environ.get("VIGIL_EMBEDDED_TERMINAL") == "1",
                       offset=args.offset, global_total=args.global_total, elapsed_offset=args.elapsed,
                       target_index=args.target_index, target_count=args.target_count)


if __name__ == "__main__":
    sys.exit(main())
