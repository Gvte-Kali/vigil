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
import threading
from pathlib import Path

from vigil_census_mount_guard import decode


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


def tree_digest(target, mount_id, progress=None):
    """Hash relative paths and file content; report live byte progress if asked."""
    def fail(error):
        raise error

    digest = hashlib.sha256()
    count = 0
    processed = 0
    total_bytes = 0
    root = os.open(target, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        require_mount(root, mount_id)
        if progress is not None:
            # Metadata-only pass provides a useful estimate without reading contents.
            # The digest remains a second, guarded pass (not a metadata hash).
            for folder, dirs, files, directory in os.fwalk(".", dir_fd=root, onerror=fail):
                require_mount(directory, mount_id)
                for name in files:
                    info = os.stat(name, dir_fd=directory, follow_symlinks=False)
                    if stat.S_ISREG(info.st_mode):
                        total_bytes += info.st_size
                    progress(0, 0, -1, folder)
            progress(0, 0, total_bytes, "")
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
                    with open(f"/proc/self/fd/{fd}", "rb") as stream:
                        while block := stream.read(4 * 1024 * 1024):
                            file_hash.update(block)
                            processed += len(block)
                            if progress is not None:
                                progress(count, processed, total_bytes, relative_name)
                    after = os.fstat(fd)
                    if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                            after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                        raise ValueError(f"fichier modifié pendant la lecture : {relative_name!r}")
                    relative = os.fsencode(relative_name)
                    digest.update(len(relative).to_bytes(8, "big") + relative + file_hash.digest())
                    count += 1
                    if progress is not None:
                        progress(count, processed, total_bytes, relative_name)
                finally:
                    os.close(fd)
    finally:
        os.close(root)
    return digest.hexdigest(), count


def check(operation, target, directory):
    if not target.startswith("/investigation/") or os.path.normpath(target) != target:
        raise ValueError("point de montage hors de la zone d’investigation")
    identity = mount_identity(target)
    key = hashlib.sha256(os.fsencode(target)).hexdigest()
    path = directory / f"integrity-{key}.json"
    if operation == "status":
        try:
            reference = json.loads(path.read_text(encoding="ascii"))
        except FileNotFoundError:
            reference = None
        valid = bool(reference and reference.get("version") == 1 and reference.get("identity") == identity)
        print(json.dumps({"target": target, "status": "recorded" if valid else "stale" if reference else "not_recorded",
                          "reference": reference if valid else None}, ensure_ascii=True))
        return 0
    if operation == "verify":
        try:
            reference = json.loads(path.read_text(encoding="ascii"))
        except FileNotFoundError as exc:
            raise ValueError("aucune référence complète pour ce montage") from exc
        if reference["version"] != 1 or reference["identity"] != identity:
            raise ValueError("référence d’un autre montage ou d’une autre session")
    else:
        path.unlink(missing_ok=True)

    started = time.monotonic()
    stop = threading.Event()
    state = [0, 0, -1, ""]
    lock = threading.Lock()

    def progress(files, done, total, current):
        with lock:
            state[:] = files, done, total, current

    def heartbeat():
        tick = 0
        while not stop.is_set():
            with lock:
                files, done, total, current = state
            elapsed = time.monotonic() - started
            rate = done / max(elapsed, 0.001)
            eta = (total - done) / rate if total > done and rate else None
            dots = "." * (1 + tick % 3)
            phase = "Enumerating" if total < 0 else "Hashing"
            pct = f"{min(100, 100 * done / total):.1f}%" if total > 0 else "unknown"
            print(f"SHA-256 {phase}{dots} {pct} | {done / 2**30:.2f} GiB"
                  f" | {rate / 2**20:.1f} MiB/s | {files} files | elapsed {elapsed:.0f}s"
                  f" | ETA {f'{eta:.0f}s' if eta is not None else 'unknown'} | {current!r}",
                  file=sys.stderr, flush=True)
            tick += 1
            stop.wait(1)

    worker = threading.Thread(target=heartbeat, daemon=True)
    worker.start()
    try:
        digest, count = tree_digest(target, identity[1], progress=progress)
    finally:
        stop.set()
        worker.join()
    if mount_identity(target) != identity:
        raise ValueError("le montage a changé pendant la lecture")
    if operation == "record":
        with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=directory, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                json.dump({"version": 1, "identity": identity, "target": target,
                           "sha256": digest, "files": count, "recorded_at": time.time()}, stream)
                stream.flush()
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
        print(f"Référence SHA-256 : {digest} ({count} fichier(s))")
        return 0
    if (digest, count) != (reference["sha256"], reference["files"]):
        print(f"Écart d’intégrité : référence {reference['sha256']} ({reference['files']} fichier(s)), "
              f"recalcul {digest} ({count} fichier(s)).")
        return 2
    print(f"Intégrité vérifiée : {digest} ({count} fichier(s)).")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("record", "verify", "status"))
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
