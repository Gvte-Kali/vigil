#!/usr/bin/env python3
"""Fingerprint the complete set of readable regular files on one mounted volume."""
import argparse
import hashlib
import json
import os
import stat
import sys
import tempfile
import time
from pathlib import Path

from vigil_census_mount_guard import decode
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from vigil.progress import LiveActivity, RecentRate, duration
from vigil.terminal_panels import operation_dashboard, phrase

BLOCK_SIZE = 4 * 1024 * 1024


def mount_identity(target):
    matches = []
    with open("/proc/self/mountinfo", encoding="utf-8", errors="surrogateescape") as stream:
        for line in stream:
            left, _, right = line.partition(" - ")
            fields, fs = left.split(), right.split()
            if decode(fields[4]) == target:
                if "ro" not in fields[5].split(","):
                    raise ValueError(f"{target}: montage non protégé en lecture seule")
                matches.append([fields[0], fields[2], decode(fields[3]), fs[0], decode(fs[1])])
    if len(matches) != 1:
        raise ValueError(f"{target}: montage introuvable ou ambigu")
    return [Path("/proc/sys/kernel/random/boot_id").read_text().strip(), *matches[0]]


def require_mount(fd, mount_id):
    with open(f"/proc/self/fdinfo/{fd}", encoding="ascii") as stream:
        actual = next((line.split()[1] for line in stream if line.startswith("mnt_id:")), None)
    if actual != mount_id or not os.fstatvfs(fd).f_flag & os.ST_RDONLY:
        raise ValueError("montage modifié ou sous-montage rencontré")


def tree_digest(target, mount_id, progress=None, *, block_size=BLOCK_SIZE):
    """Hash relative paths and file content; report live byte progress if asked."""
    def fail(error):
        raise error

    digest = hashlib.sha256()
    count = 0
    processed = 0
    if block_size <= 0:
        raise ValueError("invalid SHA-256 block size")
    root = os.open(target, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        require_mount(root, mount_id)
        for folder, dirs, files, directory in os.fwalk(".", dir_fd=root, onerror=fail):
            require_mount(directory, mount_id)
            dirs.sort(key=os.fsencode)
            for name in sorted(files, key=os.fsencode):
                fd = os.open(name, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=directory)
                try:
                    before = os.fstat(fd)
                    if not stat.S_ISREG(before.st_mode):
                        continue
                    require_mount(fd, mount_id)
                    relative_name = os.path.join(folder, name)
                    file_hash = hashlib.sha256()
                    read_bytes = 0
                    with open(f"/proc/self/fd/{fd}", "rb") as stream:
                        while block := stream.read(block_size):
                            file_hash.update(block)
                            read_bytes += len(block)
                            processed += len(block)
                            if progress is not None:
                                progress(count, processed, -1, relative_name)
                    after = os.fstat(fd)
                    if read_bytes != before.st_size:
                        raise ValueError(f"lecture incomplète : {relative_name!r}")
                    if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                            after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                        raise ValueError(f"fichier modifié pendant la lecture : {relative_name!r}")
                    relative = os.fsencode(relative_name)
                    digest.update(len(relative).to_bytes(8, "big") + relative + file_hash.digest())
                    count += 1
                    if progress is not None:
                        progress(count, processed, -1, relative_name)
                finally:
                    os.close(fd)
    finally:
        os.close(root)
    if progress is not None:
        progress(count, processed, processed, "")
    return digest.hexdigest(), count


def read_object(path):
    if path.is_symlink():
        raise ValueError(f"unsafe integrity record: {path}")
    try:
        value = json.loads(path.read_text(encoding="ascii"))
    except FileNotFoundError:
        return None
    if not isinstance(value, dict):
        raise ValueError(f"invalid integrity record: {path}")
    return value


def store_object(path, data, *, archive=False):
    with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(data, stream)
            stream.flush()
            os.fsync(stream.fileno())
            if archive and path.exists():
                os.link(path, path.with_name(f"{path.stem}-{time.time_ns()}.json"), follow_symlinks=False)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def check(operation, target, directory):
    if not target.startswith("/investigation/") or os.path.normpath(target) != target:
        raise ValueError("point de montage hors de la zone d’investigation")
    key = hashlib.sha256(os.fsencode(target)).hexdigest()
    path = directory / f"integrity-{key}.json"
    state_path = directory / f".integrity-{key}.state"
    reference = read_object(path)
    state = read_object(state_path)
    if operation == "end":
        # Called only after the guarded unmount succeeds; never retire a live mount.
        with open("/proc/self/mountinfo", encoding="utf-8", errors="surrogateescape") as mounts:
            if any(decode(line.split(" - ", 1)[0].split()[4]) == target for line in mounts):
                raise ValueError("Cannot retire a live mount integrity cycle")
        if state is not None:
            store_object(state_path, dict(state, status="closed", closed_at=time.time()))
        return 0
    identity = mount_identity(target)
    # A kernel mount ID can be reused after unmount. Each successful mount
    # explicitly starts a new cycle, independent of the kernel identifier.
    import uuid
    if operation in {"begin-full", "begin-fast"}:
        cycle = uuid.uuid4().hex
        # Invalidate the previous active state before touching the reference.
        store_object(state_path, {"identity": identity, "cycle": cycle,
                                  "status": "starting", "sha256": None},
                     archive=state is not None)
        if reference is not None:
            path.replace(directory / f"{path.stem}-{time.time_ns()}.json")
        store_object(state_path, {"identity": identity, "cycle": cycle,
                                  "status": "pending" if operation == "begin-full" else "deferred",
                                  "sha256": None})
        return 0

    cycle = state.get("cycle") if state and state.get("identity") == identity else None
    valid = bool(reference and reference.get("version") == 1
                 and reference.get("identity") == identity
                 and cycle and reference.get("cycle") == cycle
                 and state.get("status") in {"recorded", "verified", "failed"})

    def save_state(status, digest=None):
        store_object(state_path, {"identity": identity, "cycle": cycle,
                                  "status": status, "sha256": digest})

    if operation == "status":
        observed = "stale" if reference else "not_recorded"
        if cycle:
            flag = state.get("status")
            if flag in {"deferred", "pending", "starting", "failed"}:
                observed = flag
            elif valid:
                observed = "verified" if flag == "verified" and state.get("sha256") == reference.get("sha256") else "recorded"
        print(json.dumps({"target": target, "status": observed,
                          "reference": reference if valid else None}, ensure_ascii=True))
        return 0
    if operation == "defer":
        # Explicitly defer a new cycle; never retain an old baseline.
        return check("begin-fast", target, directory)
    if operation == "verify" and not valid:
        raise ValueError("No current full reference for this mount")
    if operation == "record":
        if valid:
            raise ValueError("A baseline already exists for this mount")
        if not cycle:
            raise ValueError("No active integrity cycle; remount with Vigil")
        if state.get("status") not in {"pending", "deferred", "failed"}:
            raise ValueError("Integrity cycle is not ready for recording")

    rate_samples = RecentRate()

    def format_frame(state, elapsed, dots):
        files, done, total, current = state
        rate = rate_samples.rate() or 0
        eta = duration((total - done) / rate) if total > done and rate else phrase("inconnu", "unknown")
        phase = phrase("Calcul", "Hashing")
        pct = min(99.9, 100 * done / total) if total > 0 else None
        percent_text = f"{pct:.1f}%" if pct is not None else phrase("inconnu", "unknown")
        return pct, (f"SHA-256 {phase}{dots} {percent_text} | {done / 2**30:.2f} GiB"
                     f" | {rate / 2**20:.1f} MiB/s | {files} {phrase('fichiers', 'files')} | {phrase('durée', 'elapsed')} {duration(elapsed)}"
                     f" | ETA {eta} | {current!r}")

    def dashboard(state, elapsed, dots, percent, detail):
        files, done, total, current = state
        rate = rate_samples.rate() or 0
        eta = duration((total - done) / rate) if total > done and rate else phrase("Inconnu", "Unknown")
        return operation_dashboard(
            phrase("VIGIL / INTÉGRITÉ SHA-256", "VIGIL / SHA-256 INTEGRITY"),
            [("Target", target)], [(phrase("Fichiers lus", "Files read"), files),
             (phrase("Volume lu", "Bytes read"), f"{done / 2**30:.2f} GiB"),
             (phrase("Débit", "Rate"), f"{rate / 2**20:.1f} MiB/s")],
            (percent, phrase("Calcul SHA-256", "SHA-256 hashing") + dots,
             [("Elapsed", duration(elapsed)), ("ETA", eta),
              (phrase("Progression", "Progress"), f"{percent:.1f}%" if percent is not None else phrase("Volume total non déterminé", "Total volume unknown")),
              (phrase("Fichier courant", "Current file"), current or "—")]))
    activity = LiveActivity("integrity", interval=1, formatter=format_frame, plain=True,
                            dashboard=dashboard if os.environ.get("VIGIL_SCAN_VERBOSE") != "1" else None)
    activity.set_state(0, 0, -1, "")
    def update(files, done, total, current):
        rate_samples.observe(done)
        activity.set_state(files, done, total, current)

    try:
        with activity:
            digest, count = tree_digest(target, identity[1], progress=update)
            if mount_identity(target) != identity:
                raise ValueError("le montage a changé pendant la lecture")
            if operation == "record":
                store_object(path, {"version": 1, "identity": identity, "cycle": cycle, "target": target,
                                    "sha256": digest, "files": count, "recorded_at": time.time()},
                             archive=reference is not None)
                save_state("recorded", digest)
                activity.outcome("Completed", "SHA-256 reference recorded")
                print(f"Référence SHA-256 : {digest} ({count} fichier(s))")
                return 0
            if (digest, count) != (reference["sha256"], reference["files"]):
                save_state("failed", reference["sha256"])
                activity.outcome("Failed", "SHA-256 mismatch")
                print(f"Écart d’intégrité : référence {reference['sha256']} ({reference['files']} fichier(s)), "
                      f"recalcul {digest} ({count} fichier(s)).")
                return 2
            save_state("verified", digest)
            activity.outcome("Completed", "SHA-256 reference verified")
    except (OSError, ValueError):
        try:
            save_state("failed")
        except OSError:
            pass
        raise
    print(f"Intégrité vérifiée : {digest} ({count} fichier(s)).")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("record", "verify", "status", "defer", "begin-full", "begin-fast", "end"))
    parser.add_argument("target")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        return check(args.operation, args.target, args.directory)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Intégrité non vérifiable : {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
