"""YARA provenance and maintenance of retired local catalogues."""
import hashlib
import json
import os
import stat
import re
from pathlib import Path
import fcntl

if __package__:
    from .yara_manager import CUSTOM
else:
    from yara_manager import CUSTOM

STORE = CUSTOM.parent / "catalogue"
SOURCES = {
    "reversinglabs": ("reversinglabs/reversinglabs-yara-rules", "standard"),
    "signature-base": ("Neo23x0/signature-base", "deep"),
    "elastic": ("elastic/protections-artifacts", "deep"),
    "jpcert": ("JPCERTCC/jpcert-yara", "standard"),
    "volexity": ("volexity/threat-intel", "standard"),
    "community": ("Yara-Rules/rules", "deep"),
    "bart-blaze": ("bartblaze/Yara-rules", "deep"),
    "atr": ("advanced-threat-research/Yara-Rules", "deep"),
    "mandiant": ("mandiant/red_team_tool_countermeasures", "deep"),
}

def namespace_origin(namespace):
    """Decode the exact collection and source digest used by the compiler."""
    if namespace in {"vigil", "custom"}:
        return {"collection": namespace, "source_sha256": None}
    for key in SOURCES:
        prefix = key.replace("-", "_") + "_"
        if namespace.startswith(prefix):
            digest = namespace[len(prefix):]
            if re.fullmatch(r"[0-9a-f]{64}", digest):
                return {"collection": key, "source_sha256": digest}
    return {"collection": "unknown", "source_sha256": None}


def status():
    result = {}
    for key in SOURCES:
        try:
            result[key] = json.loads((STORE / (key + ".json")).read_text())
        except (OSError, ValueError):
            result[key] = {}
    return result

def deprecated_path(path):
    """Recognize explicitly deprecated upstream directories and file names."""
    parts = Path(path).parts
    return any(part.casefold() == "deprecated" for part in parts[:-1]) or (
        bool(parts) and bool(re.search(r"(?:^|[_.-])deprecated(?:$|[_.-])", parts[-1], re.I))
    )


def excluded_utility(key, path):
    # This upstream utility matches ordinary words, not just domain names.
    return key == "community" and path == "utils/domain.yar"


def repair_source(key, path, source):
    """Repair the reviewed empty alternative without changing other signatures."""
    if key == "community" and path == "malware/RAT_PoetRATPython.yar":
        return source.replace("$grammer_massacre = /BADD|Bad Error Happened|/",
                              "$grammer_massacre = /BADD|Bad Error Happened/")
    return source


USB_MALWARE_CATEGORIES = frozenset({
    "backdoor", "downloader", "exploit", "infostealer",
    "ransomware", "rootkit", "trojan", "virus",
})


def usb_source_allowed(key, path):
    """Conservative initial USB policy; unreviewed collections remain installed."""
    if key != "reversinglabs" or not path:
        return False
    parts = Path(path).parts
    return (len(parts) == 3 and parts[0] == "yara"
            and parts[1] in USB_MALWARE_CATEGORIES
            and Path(path).suffix.lower() in {".yar", ".yara"}
            and not deprecated_path(path))


def sources(profile):
    result = {}
    for key, meta in status().items():
        if not meta or key != "reversinglabs":
            continue
        for name, source in meta["sources"].items():
            path = meta.get("source_paths", {}).get(name)
            if not usb_source_allowed(key, path):
                continue
            repaired = repair_source(key, path, source)
            if repaired != source:
                name = hashlib.sha256(repaired.encode()).hexdigest()
            result[key.replace("-", "_") + "_" + name] = repaired
    return result

def install(key, log=print):
    """Report the retirement of the old downloader to existing callers."""
    raise ValueError(f"{key}: remote collections were replaced by bundled signatures")


def describe():
    if __package__:
        from .yara_manager import bundled_manifest
    else:
        from yara_manager import bundled_manifest
    return "\n".join(f"{row['profile']} · {', '.join(row['ids'])} · {row['repository']}"
                     for row in bundled_manifest())


def purge_legacy(log=print):
    """Remove only known retired collection entries using a pinned directory."""
    if STORE.resolve() != STORE.absolute():
        raise ValueError("Unsafe legacy YARA directory")
    try:
        folder = os.open(STORE, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return []
    removed = []
    try:
        lock_fd = os.open(".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK,
                          0o600, dir_fd=folder)
        with os.fdopen(lock_fd, "rb") as lock:
            if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
                raise ValueError("Unsafe legacy YARA lock")
            fcntl.flock(lock, fcntl.LOCK_EX)
            for key in SOURCES:
                name = key + ".json"
                try:
                    os.unlink(name, dir_fd=folder)
                except FileNotFoundError:
                    continue
                removed.append(name)
                log(f"{key}: obsolete collection removed")
    finally:
        os.close(folder)
    return removed
