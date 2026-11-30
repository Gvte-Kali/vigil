"""Shared YARA rule store for Vigil frontends (Linux)."""
from __future__ import annotations

import fcntl
import hashlib
import os
from pathlib import Path
import stat
import tempfile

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


def _compile(official, custom, profile='deep'):
    import yara
    sources = {"vigil": official}
    if custom.strip():
        sources["custom"] = custom
    if __package__:
        from .yara_catalogue import sources as catalogue_sources
    else:
        from yara_catalogue import sources as catalogue_sources
    sources.update(catalogue_sources(profile))
    return yara.compile(sources=sources, includes=False)


def snapshot(profile='deep'):
    """Return compiled rules and fingerprint of the exact source snapshot."""
    official, custom = _read(OFFICIAL), _custom()
    compiled = _compile(official, custom, profile)
    digest = hashlib.sha256()
    if __package__:
        from .yara_catalogue import sources as catalogue_sources
    else:
        from yara_catalogue import sources as catalogue_sources
    for source in (official, custom, *catalogue_sources(profile).values()):
        data = source.encode("utf-8")
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return compiled, digest.hexdigest()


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
        _compile(_read(OFFICIAL), candidate)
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
