"""Download and validate analyst-selected YARA collections."""
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile
import fcntl

if __package__:
    from .yara_externals import DEFAULT_EXTERNALS
else:
    from yara_externals import DEFAULT_EXTERNALS

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "data/state/yara/catalogue"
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
    if key != "reversinglabs":
        raise ValueError("Collection not approved for USB malware scanning")
    import yara
    repo, profile = SOURCES[key]
    STORE.mkdir(parents=True, exist_ok=True, mode=0o750)
    with (STORE / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null")
            log(f"{key}: downloading {repo}")
            subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "protocol.file.allow=never", "clone", "--depth", "1", "--", "https://github.com/" + repo + ".git", str(root)], env=env, check=True, timeout=300, capture_output=True)
            log(f"{key}: download complete; validating sources")
            revision = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], env=env, timeout=15, text=True).strip()
            accepted, rejected, seen = {}, [], set()
            source_paths = {}
            excluded_deprecated = []
            excluded_utilities = []
            excluded_policy = []
            total = 0
            for path in sorted(root.rglob("*")):
                if path.is_symlink() or not path.is_file() or path.suffix.lower() not in {".yar", ".yara"}:
                    continue
                relative = str(path.relative_to(root))
                if deprecated_path(relative):
                    excluded_deprecated.append(relative)
                    log(f"{key}: excluded deprecated source: {relative}")
                    continue
                if excluded_utility(key, relative):
                    excluded_utilities.append(relative)
                    log(f"{key}: excluded non-detection utility: {relative}")
                    continue
                if not usb_source_allowed(key, relative):
                    excluded_policy.append(relative)
                    continue
                try:
                    if path.stat().st_size > 2 * 1024 * 1024:
                        raise ValueError("file too large")
                    source = path.read_text(encoding="utf-8")
                    digest = hashlib.sha256(source.encode()).hexdigest()
                    if digest in seen:
                        continue
                    yara.compile(source=source, includes=False, externals=DEFAULT_EXTERNALS)
                    total += len(source.encode())
                    if total > 64 * 1024 * 1024:
                        raise RuntimeError("collection exceeds size limit")
                    seen.add(digest)
                    accepted[digest] = source
                    source_paths[digest] = str(path.relative_to(root))
                except (ValueError, UnicodeError, yara.Error) as error:
                    rejected.append([str(path.relative_to(root)), str(error)])
                    log(f"{key}: rejected {path.relative_to(root)}: {error}")
            if not accepted:
                raise ValueError("No compatible YARA files")
            yara.compile(sources=accepted, includes=False, externals=DEFAULT_EXTERNALS)
            licenses = {p.name: p.read_text(errors="replace") for p in root.iterdir()
                        if p.is_file() and not p.is_symlink() and p.name.lower().startswith(("license", "copying")) and p.stat().st_size < 262144}
            meta = {"repo": repo, "revision": revision, "profile": profile, "sources": accepted,
                    "rejected": rejected, "licenses": licenses, "source_paths": source_paths, "excluded_deprecated": excluded_deprecated, "excluded_utilities": excluded_utilities, "excluded_policy": excluded_policy}
            fd, name = tempfile.mkstemp(dir=STORE)
            try:
                with os.fdopen(fd, "w") as stream:
                    json.dump(meta, stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(name, STORE / (key + ".json"))
            finally:
                if os.path.exists(name):
                    os.unlink(name)
            log(f"{key}: installed {len(accepted)} files; rejected {len(rejected)}; deprecated excluded {len(excluded_deprecated)}; utilities excluded {len(excluded_utilities)}")
            return len(accepted), len(rejected)

def describe():
    return "\n".join(f"{key}: {len(meta.get('sources', {}))} files / {len(meta.get('rejected', []))} rejected" if meta else f"{key}: —" for key, meta in status().items())

def install_all(log=print):
    results = []
    for key in ("reversinglabs",):
        try:
            results.append(f"{key}: {install(key, log)}")
        except Exception as error:
            message = f"{key}: {error}"
            if isinstance(error, subprocess.CalledProcessError):
                message += "\n" + (error.stderr or b"").decode("utf-8", "replace")
            log(message)
            results.append(message)
    return "\n".join(results)

def uninstall(key, log=print):
    if key not in SOURCES:
        raise ValueError("Unknown collection")
    STORE.mkdir(parents=True, exist_ok=True, mode=0o750)
    with (STORE / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        (STORE / (key + ".json")).unlink(missing_ok=True)
    log(f"{key}: collection removed")
    return f"{key}: collection removed"

def purge_legacy(log=print):
    """Remove obsolete collection stores, preserving native and custom rules."""
    STORE.mkdir(parents=True, exist_ok=True, mode=0o750)
    with (STORE / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for key in SOURCES:
            if key == "reversinglabs":
                continue
            path = STORE / (key + ".json")
            if path.exists() or path.is_symlink():
                path.unlink()
                log(f"{key}: obsolete collection removed")
