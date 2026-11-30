"""Shared YARA rule store for Vigil frontends (Linux)."""
from __future__ import annotations

import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import time
import pwd

if __package__:
    from .yara_externals import DEFAULT_EXTERNALS
else:
    from yara_externals import DEFAULT_EXTERNALS

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = ROOT / "config/yara/vigil_triage.yar"
CUSTOM = ROOT / "data/state/yara/custom.yar"
MAX_BYTES = 2 * 1024 * 1024


def _read(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("YARA source must be a regular file")
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("YARA source exceeds size limit")
    return data.decode("utf-8")


def _custom():
    try:
        return _read(CUSTOM)
    except FileNotFoundError:
        return ""


def _sources(official, custom, profile):
    result = {"vigil": official}
    if custom.strip():
        result["custom"] = custom
    base = OFFICIAL.parent
    manifest = json.loads(_read(base / "manifest.json"))
    if manifest.get("schema_version") != 1:
        raise ValueError("Invalid bundled YARA manifest")
    for entry in manifest["rules"]:
        relative = Path(entry["path"])
        if len(relative.parts) != 2 or relative.parts[0] not in {"standard", "deep"} or relative.suffix != ".yar":
            raise ValueError("Invalid bundled YARA path")
        if relative.parts[0] == "deep" and profile == "standard":
            continue
        source = _read(base / relative)
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        result["reversinglabs_" + digest] = source
    return result


def _compile(official, custom, profile='deep'):
    import yara
    return yara.compile(sources=_deduplicate(_sources(official, custom, profile)), includes=False, externals=DEFAULT_EXTERNALS)


def _deduplicate(sources):
    """Deduplicate identical external source files, preserving native/custom rules."""
    result = {}
    seen = set()
    for namespace, source in sorted(sources.items()):
        if namespace not in {"vigil", "custom"}:
            digest = hashlib.sha256(source.encode("utf-8")).digest()
            if digest in seen:
                continue
            seen.add(digest)
        result[namespace] = source
    return result


def _source_snapshot(profile):
    if profile not in {"standard", "deep"}:
        raise ValueError("Invalid YARA profile")
    sources = _deduplicate(_sources(_read(OFFICIAL), _custom(), profile))
    digest = hashlib.sha256()
    for namespace, source in sorted(sources.items()):
        for value in (namespace, source):
            data = value.encode("utf-8")
            digest.update(len(data).to_bytes(8, "big"))
            digest.update(data)
    fingerprint = digest.hexdigest()
    return sources, fingerprint


def snapshot(profile='deep', force=False):
    """Fingerprint and compile the same immutable in-memory source snapshot."""
    import yara
    sources, fingerprint = _source_snapshot(profile)
    return _cached_compile(yara, sources, fingerprint, profile, force=force), fingerprint


def _verified_cache_bytes(stream):
    """Check a versioned checksum envelope before passing bytes to libyara."""
    expected = stream.read(32)
    payload = stream.read(256 * 1024 * 1024 + 1)
    if len(expected) != 32 or len(payload) > 256 * 1024 * 1024:
        raise ValueError("Invalid compiled cache size")
    if hashlib.sha256(payload).digest() != expected:
        raise ValueError("Compiled cache checksum mismatch")
    return payload


def profile_status():
    """Inspect current caches without compiling or modifying anything."""
    import yara
    result = {}
    for profile in ("standard", "deep"):
        _, fingerprint = _source_snapshot(profile)
        row = {"state": "missing", "rules": None, "bytes": None}
        result[profile] = row
        try:
            fd = os.open(_cache_directory(yara), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                info = os.fstat(fd)
                if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
                    row["state"] = "unsafe"
                    continue
                name = profile + "-" + fingerprint + ".yarc"
                try:
                    cached = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
                except FileNotFoundError:
                    if any(n.startswith(profile + "-") and n.endswith(".yarc") for n in os.listdir(fd)):
                        row["state"] = "stale"
                    continue
                with os.fdopen(cached, "rb") as stream:
                    info = os.fstat(stream.fileno())
                    if not (stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
                            and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1):
                        row["state"] = "unsafe"
                        continue
                    compiled = yara.load(file=io.BytesIO(_verified_cache_bytes(stream)))
                    row.update(state="ready", rules=sum(1 for _ in compiled), bytes=info.st_size)
            finally:
                os.close(fd)
        except FileNotFoundError:
            pass
        except (OSError, yara.Error, TypeError, ValueError):
            row["state"] = "invalid"
    return result


def _cache_directory(yara):
    """Private per-UID cache; never load compiled data from shared catalogue storage."""
    identity = hashlib.sha256(
        ("checksum-v3-filetype|" + str(ROOT) + "|" + str(yara.__version__) + "|" + sys.version +
         "|" + sys.platform + "|" + os.uname().machine).encode()
    ).hexdigest()
    home = Path(pwd.getpwuid(os.geteuid()).pw_dir)
    return home / (".vigil-yara-" + identity)


def _cached_compile(yara, sources, fingerprint, profile, force=False):
    directory = _cache_directory(yara)
    try:
        directory.mkdir(mode=0o700, exist_ok=True)
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return yara.compile(sources=sources, includes=False, externals=DEFAULT_EXTERNALS)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            return yara.compile(sources=sources, includes=False, externals=DEFAULT_EXTERNALS)
        # Anchor operations to the verified directory descriptor.
        base = Path("/proc/self/fd") / str(fd)
        name = profile + "-" + fingerprint + ".yarc"
        try:
            if force:
                raise FileNotFoundError("forced rebuild")
            cached = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(cached, "rb") as stream:
                info = os.fstat(stream.fileno())
                if (stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
                        and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1):
                    return yara.load(file=io.BytesIO(_verified_cache_bytes(stream)))
        except (OSError, yara.Error, ValueError):
            pass
        compiled = yara.compile(sources=sources, includes=False, externals=DEFAULT_EXTERNALS)
        temporary = None
        try:
            tmpfd, temporary = tempfile.mkstemp(dir=base, prefix=".compiled-")
            with os.fdopen(tmpfd, "wb") as stream:
                buffer = io.BytesIO()
                compiled.save(file=buffer)
                payload = buffer.getvalue()
                if len(payload) > 256 * 1024 * 1024:
                    raise ValueError("Compiled cache exceeds size limit")
                stream.write(hashlib.sha256(payload).digest())
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, base / name)
            temporary = None
            # Keep only the current cache for this profile. Concurrent scans
            # retain their open descriptors and may safely rebuild on a miss.
            for old in os.listdir(fd):
                if old.startswith(profile + "-") and old.endswith(".yarc") and old != name:
                    try:
                        os.unlink(old, dir_fd=fd)
                    except OSError:
                        pass
        except (OSError, yara.Error, ValueError):
            pass
        finally:
            if temporary is not None:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
        return compiled
    finally:
        os.close(fd)


def prepare_profiles(log=print, force=False):
    """Warm both profiles once after a catalogue operation."""
    result = {}
    for profile in ("standard", "deep"):
        log(f"{profile}: preparing YARA cache")
        start = time.monotonic()
        compiled, fingerprint = snapshot(profile, force=force)
        try:
            count = sum(1 for _ in compiled)
        except TypeError:
            count = None
        result[profile] = {"sha256": fingerprint, "rules": count,
                           "seconds": round(time.monotonic() - start, 2)}
        log(f"{profile}: {result[profile]}")
    return result


def validate():
    _, digest = snapshot()
    return {"sha256": digest, "custom_path": str(CUSTOM)}


def import_rules(path):
    """Append a trusted analyst-selected source, only after successful compilation."""
    incoming = _read(Path(path))
    if not incoming.strip():
        raise ValueError("Empty YARA source")
    CUSTOM.parent.mkdir(mode=0o750, parents=True, exist_ok=True)
    with (CUSTOM.parent / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        old = _custom()
        candidate = old + "\n" + incoming + "\n"
        if len(candidate.encode("utf-8")) > MAX_BYTES:
            raise ValueError("Combined custom rules exceed size limit")
        for profile in ('standard', 'deep'):
            _compile(_read(OFFICIAL), candidate, profile)
        fd, name = tempfile.mkstemp(dir=CUSTOM.parent, prefix=".rules-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                os.fchmod(stream.fileno(), 0o644)
                stream.write(candidate)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, CUSTOM)
        finally:
            if os.path.exists(name):
                os.unlink(name)
    return validate()


def export_rules():
    """Return custom source for a frontend to save."""
    return _custom()
