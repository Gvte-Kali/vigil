"""Shared YARA rule store for Vigil frontends (Linux)."""
from __future__ import annotations

from contextlib import contextmanager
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
CHECKOUT_RULES = ROOT / "config/yara"
RULE_DIRECTORY = CHECKOUT_RULES if CHECKOUT_RULES.is_dir() else Path(sys.prefix) / "share/vigil/yara"
OFFICIAL = RULE_DIRECTORY / "vigil_triage.yar"


def _state_directory():
    configured = os.environ.get("VIGIL_STATE_DIR")
    if configured and Path(configured).is_absolute():
        return Path(configured)
    if RULE_DIRECTORY == CHECKOUT_RULES:
        return ROOT / "data/state"
    xdg = Path(os.environ.get("XDG_STATE_HOME", ""))
    return (xdg if xdg.is_absolute() else Path.home() / ".local/state") / "vigil"


CUSTOM = _state_directory() / "yara/custom.yar"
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


def _custom(path=None):
    try:
        return _read(CUSTOM if path is None else path)
    except FileNotFoundError:
        return ""


def _check_store_directory(path):
    if path.resolve() != path.absolute() or path.resolve().is_relative_to("/investigation"):
        raise ValueError("Unsafe YARA state directory")
    if path.exists():
        info = path.stat()
        if not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o022:
            raise ValueError(f"YARA state directory is writable by other users: {path} "
                             f"(mode {stat.S_IMODE(info.st_mode):04o}, uid {info.st_uid}, gid {info.st_gid}). "
                             "Remove group/other write permissions from this directory before retrying.")


def _check_lock(fd):
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_nlink != 1 or info.st_mode & 0o077:
        raise ValueError("Unsafe YARA lock")


def imported_sources(profile, include_disabled=False):
    """Individual imports, stored independently of the legacy aggregate."""
    folder = CUSTOM.parent / "imports" / profile
    if not folder.exists():
        return {}
    _check_store_directory(CUSTOM.parent)
    _check_store_directory(folder)
    return {p.name: _read(p) for p in sorted(folder.glob("*.yar"))
            if include_disabled or not p.with_suffix(".disabled").exists()}


def legacy_path(profile):
    return CUSTOM if profile == "standard" else CUSTOM.with_name("custom-deep.yar")


def import_inventory():
    rows = []
    for profile in ("standard", "deep"):
        folder = CUSTOM.parent / "imports" / profile
        legacy = legacy_path(profile)
        if _custom(legacy).strip():
            rows.append(dict(profile=profile, key="legacy", name=legacy.name, active=not legacy.with_suffix(".disabled").exists()))
        for name in imported_sources(profile, include_disabled=True):
            path = folder / name
            try:
                label = _read(path.with_suffix(".name"))
            except FileNotFoundError:
                label = name
            rows.append(dict(profile=profile, key=name, name=label,
                             active=not path.with_suffix(".disabled").exists()))
    return rows


def _sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _journal_write(entries):
    target = CUSTOM.parent / ".pending-transaction.json"
    fd, name = tempfile.mkstemp(dir=CUSTOM.parent, prefix=".journal-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(entries, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, target)
        _sync_directory(CUSTOM.parent)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _recover_transaction():
    journal = CUSTOM.parent / ".pending-transaction.json"
    try:
        entries = json.loads(_read(journal))
    except FileNotFoundError:
        return
    for relative, previous in reversed(entries):
        path = CUSTOM.parent / relative
        if not path.is_relative_to(CUSTOM.parent) or ".." in Path(relative).parts:
            raise ValueError("Unsafe YARA transaction path")
        _check_store_directory(path.parent)
        if previous is None:
            path.unlink(missing_ok=True)
        else:
            fd, name = tempfile.mkstemp(dir=path.parent, prefix=".recover-")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    stream.write(previous)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(name, path)
            finally:
                if os.path.exists(name):
                    os.unlink(name)
        _sync_directory(path.parent)
    journal.unlink()
    _sync_directory(CUSTOM.parent)


def _begin_transaction(paths):
    entries = []
    for path in sorted(set(paths)):
        try:
            previous = _read(path)
        except FileNotFoundError:
            previous = None
        entries.append((str(path.relative_to(CUSTOM.parent)), previous))
    if len(json.dumps(entries).encode()) > MAX_BYTES:
        raise ValueError("YARA transaction journal exceeds size limit")
    _journal_write(entries)


def _commit_transaction(paths):
    for directory in {path.parent for path in paths}:
        _sync_directory(directory)
    (CUSTOM.parent / ".pending-transaction.json").unlink()
    _sync_directory(CUSTOM.parent)


def change_imports(changes, log=print, disabled=None, removed=None):
    """Apply a batch of custom import changes, restoring files on failure."""
    CUSTOM.parent.mkdir(mode=0o750, parents=True, exist_ok=True)
    _check_store_directory(CUSTOM.parent)
    if CUSTOM.parent.resolve() != CUSTOM.parent.absolute() or CUSTOM.parent.resolve().is_relative_to("/investigation"):
        raise ValueError("Unsafe YARA state directory")
    lock_fd = os.open(CUSTOM.parent / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(lock_fd, "rb") as lock:
        _check_lock(lock.fileno())
        fcntl.flock(lock, fcntl.LOCK_EX)
        _recover_transaction()
        known = {(r["profile"], r["key"]): r for r in import_inventory()}
        if any((p, k) not in known or action not in {"enable", "disable", "delete"}
               for p, k, action in changes):
            raise ValueError("Unknown import or operation")
        if len({(p, k) for p, k, _ in changes}) != len(changes):
            raise ValueError("Duplicate import operation")
        if disabled is not None:
            disabled = set(disabled)
            if not disabled <= {entry["repository"] for entry in bundled_manifest()}:
                raise ValueError("Unknown YARA collection")
        if removed is not None:
            removed = set(removed)
            if not removed <= {entry['repository'] for entry in bundled_manifest()}:
                raise ValueError('Unknown removed YARA collection')
        paths = []
        if removed is not None:
            paths.append(CUSTOM.parent / 'removed-collections.json')
        for profile, key, action in changes:
            path = legacy_path(profile) if key == 'legacy' else CUSTOM.parent / 'imports' / profile / key
            paths.extend((path, path.with_suffix('.disabled'), path.with_suffix('.name')))
        if disabled is not None:
            paths.append(CUSTOM.parent / 'disabled-collections.json')
        _begin_transaction(paths)
        undo = []
        with tempfile.TemporaryDirectory(dir=CUSTOM.parent, prefix=".import-change-") as backup:
            try:
                for index, (profile, key, action) in enumerate(changes):
                    path = legacy_path(profile) if key == "legacy" else CUSTOM.parent / "imports" / profile / key
                    marker = path.with_suffix(".disabled")
                    log(f"[INFO] {action}: {known[(profile, key)]['name']} ({profile})")
                    if action == "disable" and not marker.exists():
                        fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
                        os.close(fd)
                        undo.append((marker, None))
                    elif action == "enable" and marker.exists():
                        dest = Path(backup) / f"{index}-marker"
                        os.replace(marker, dest)
                        undo.append((marker, dest))
                    elif action == "delete":
                        for source in (path, marker, path.with_suffix(".name")):
                            if source.exists():
                                dest = Path(backup) / f"{index}-{source.suffix}"
                                os.replace(source, dest)
                                undo.append((source, dest))
                if disabled is not None:
                    target = CUSTOM.parent / "disabled-collections.json"
                    if target.exists():
                        dest = Path(backup) / "previous-collections"
                        os.replace(target, dest)
                        undo.append((target, dest))
                    else:
                        undo.append((target, None))
                    fd, name = tempfile.mkstemp(dir=CUSTOM.parent, prefix=".collections-")
                    try:
                        with os.fdopen(fd, "w", encoding="utf-8") as stream:
                            json.dump(sorted(disabled), stream)
                            stream.flush()
                            os.fsync(stream.fileno())
                        os.replace(name, target)
                    finally:
                        if os.path.exists(name):
                            os.unlink(name)
                    log(f"[INFO] Disabled bundled collections: {', '.join(sorted(disabled)) or 'none'}")
                if removed is not None:
                    target = CUSTOM.parent / "removed-collections.json"
                    fd, name = tempfile.mkstemp(dir=CUSTOM.parent, prefix=".removed-")
                    try:
                        with os.fdopen(fd, "w", encoding="utf-8") as stream:
                            json.dump(sorted(removed), stream)
                            stream.flush()
                            os.fsync(stream.fileno())
                        os.replace(name, target)
                    finally:
                        if os.path.exists(name):
                            os.unlink(name)
                    log(f"[INFO] Removed bundled collections: {', '.join(sorted(removed)) or 'none'}")
                result = prepare_profiles(log, force=True, locked=True)
                _commit_transaction(paths)
            except Exception:
                _recover_transaction()
                log("[ERROR] Import changes rolled back")
                prepare_profiles(log, force=True, locked=True)
                raise
        return result


def active_custom(profile):
    legacy = legacy_path(profile)
    source = "" if legacy.with_suffix(".disabled").exists() else _custom(legacy)
    combined = "\n".join([source, *imported_sources(profile).values()])
    if len(combined.encode("utf-8")) > MAX_BYTES:
        raise ValueError("Combined custom rules exceed size limit")
    return combined


def custom_identifiers():
    """Read both custom profiles using the same namespace and externals as scans."""
    standard = active_custom("standard")
    deep = active_custom("deep")
    if not standard.strip() and not deep.strip():
        return {}
    import yara

    def identifiers(source):
        if not source.strip():
            return set()
        try:
            return {rule.identifier for rule in yara.compile(
                source=source, includes=False, externals=DEFAULT_EXTERNALS, error_on_warning=True)}
        except yara.Error as error:
            raise ValueError(f"Invalid custom YARA rules: {error}") from error

    base = identifiers(standard)
    return {"standard": sorted(base), "deep": sorted(identifiers(standard + "\n" + deep) - base)}


def bundled_manifest(official=None):
    manifest = json.loads(_read(OFFICIAL.parent / "manifest.json"))
    if manifest.get("schema_version") != 1 or not isinstance(manifest.get("rules"), list):
        raise ValueError("Invalid bundled YARA manifest")
    if official is not None and hashlib.sha256(official.encode("utf-8")).hexdigest() != manifest["native_test"]["sha256"]:
        raise ValueError("Bundled YARA checksum mismatch: vigil_triage.yar")
    return manifest["rules"]


def removed_collections():
    try:
        values = json.loads(_read(CUSTOM.parent / 'removed-collections.json'))
    except FileNotFoundError:
        return set()
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise ValueError('Invalid removed YARA collections')
    return set(values)


def disabled_collections():
    """Persistent local exclusions; bundled source files remain immutable."""
    try:
        values = json.loads(_read(CUSTOM.parent / "disabled-collections.json"))
    except FileNotFoundError:
        return set()
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise ValueError("Invalid disabled YARA collections")
    return set(values)


def set_disabled_collections(values, log=print):
    """Use the same batch transaction for bundled and imported collections."""
    return change_imports([], log, disabled=values)


def _sources(official, custom, profile, disabled=None):
    result = {"vigil": official}
    if custom.strip():
        result["custom"] = custom
    base = OFFICIAL.parent
    seen = set()
    identifiers = set()
    disabled = (disabled_collections() if disabled is None else set(disabled)) | removed_collections()
    for entry in bundled_manifest(official):
        relative = Path(entry["path"])
        if (relative.is_absolute() or len(relative.parts) < 2 or ".." in relative.parts
                or relative.parts[0] not in {"standard", "deep"} or relative.suffix != ".yar"
                or relative.parts[0] != entry["profile"] or relative in seen):
            raise ValueError(f"Invalid bundled YARA path: {relative}")
        seen.add(relative)
        ids = entry["ids"]
        if not ids or len(set(ids)) != len(ids) or identifiers.intersection(ids):
            raise ValueError(f"Duplicate or missing bundled YARA identifiers: {relative}")
        identifiers.update(ids)
        source_path = base / relative
        if source_path.resolve() != source_path.absolute():
            raise ValueError(f"Symlink in bundled YARA source: {relative}")
        source = _read(source_path)
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        if digest != entry["sha256"]:
            raise ValueError(f"Bundled YARA checksum mismatch: {relative}")
        if entry["repository"] in disabled:
            continue
        if profile == "deep" or relative.parts[0] == "standard":
            provider = entry["repository"].split("/")[0].lower()
            provider = {"jpcertcc": "jpcert", "advanced-threat-research": "atr",
                        "bartblaze": "bart_blaze"}.get(provider, provider)
            result[provider + "_" + digest] = source
    return result


def _compile(official, custom, profile='deep'):
    import yara
    rules = yara.compile(sources=_deduplicate(_sources(official, custom, profile)),
                         includes=False, externals=DEFAULT_EXTERNALS, error_on_warning=True)
    names = [rule.identifier for rule in rules]
    if len(set(names)) != len(names):
        raise ValueError("Duplicate YARA rule identifier across sources")
    return rules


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
    custom = active_custom("standard")
    if profile == "deep":
        custom += "\n" + active_custom("deep")
    sources = _deduplicate(_sources(_read(OFFICIAL), custom, profile))
    digest = hashlib.sha256()
    for namespace, source in sorted(sources.items()):
        for value in (namespace, source):
            data = value.encode("utf-8")
            digest.update(len(data).to_bytes(8, "big"))
            digest.update(data)
    fingerprint = digest.hexdigest()
    return sources, fingerprint


@contextmanager
def _store_lock():
    CUSTOM.parent.mkdir(mode=0o750, parents=True, exist_ok=True)
    _check_store_directory(CUSTOM.parent)
    fd = os.open(CUSTOM.parent / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "rb") as lock:
        _check_lock(lock.fileno())
        fcntl.flock(lock, fcntl.LOCK_EX)
        _recover_transaction()
        yield


def snapshot(profile='deep', force=False):
    """Compile under the same lock as catalogue updates and cache publication."""
    import yara
    with _store_lock():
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
        ("checksum-v4-bundled|" + str(ROOT) + "|" + str(yara.__version__) + "|" + sys.version +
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
        return yara.compile(sources=sources, includes=False, externals=DEFAULT_EXTERNALS, error_on_warning=True)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            return yara.compile(sources=sources, includes=False, externals=DEFAULT_EXTERNALS, error_on_warning=True)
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
        compiled = yara.compile(sources=sources, includes=False, externals=DEFAULT_EXTERNALS, error_on_warning=True)
        names = [rule.identifier for rule in compiled]
        if len(set(names)) != len(names):
            raise ValueError("Duplicate YARA rule identifier across sources")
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


def prepare_profiles(log=print, force=False, *, locked=False):
    """Warm both profiles once after a catalogue operation."""
    if not locked:
        with _store_lock():
            return prepare_profiles(log, force, locked=True)
    import yara
    log(f"[INFO] YARA {yara.__version__} — force rebuild: {force}")
    result = {}
    for profile in ("standard", "deep"):
        log(f"[INFO] {profile}: validating source integrity and loading active rules")
        start = time.monotonic()
        sources, fingerprint = _source_snapshot(profile)
        log(f"[INFO] {profile}: {len(sources)} namespaces, {sum(len(s.encode()) for s in sources.values())} source bytes")
        log(f"[INFO] {profile}: SHA-256 {fingerprint}")
        log(f"[INFO] {profile}: compiling / loading cache")
        compiled = _cached_compile(yara, sources, fingerprint, profile, force=force)
        try:
            count = sum(1 for _ in compiled)
        except TypeError:
            count = None
        result[profile] = {"sha256": fingerprint, "rules": count,
                           "seconds": round(time.monotonic() - start, 2)}
        log(f"[OK] {profile}: {count} compiled rules in {result[profile]['seconds']} s")
    states = profile_status()
    for profile, state in states.items():
        log(f"[INFO] {profile}: cache verification: {state['state']}, {state['bytes']} bytes")
        if state["state"] != "ready":
            raise ValueError(f"{profile}: compiled cache not verified ({state['state']})")
    log("[OK] Both profile caches verified")
    return result


def validate():
    _, digest = snapshot()
    return {"sha256": digest, "custom_path": str(CUSTOM)}


def import_rules(path, profile="standard", log=print):
    """Install a local source after validating both complete profiles."""
    path = Path(path)
    if path.suffix.lower() not in {".yar", ".yara"} or profile not in {"standard", "deep"}:
        raise ValueError("Select a .yar or .yara file and a valid YARA profile")
    incoming = _read(path)
    if not incoming.strip():
        raise ValueError("Empty YARA source")
    folder = CUSTOM.parent / "imports" / profile
    if CUSTOM.parent.resolve() != CUSTOM.parent.absolute() or CUSTOM.parent.resolve().is_relative_to("/investigation"):
        raise ValueError("Unsafe YARA rule store")
    folder.mkdir(mode=0o750, parents=True, exist_ok=True)
    _check_store_directory(CUSTOM.parent)
    _check_store_directory(folder.parent)
    _check_store_directory(folder)
    if folder.resolve() != folder.absolute():
        raise ValueError("Unsafe YARA imports directory")
    target = folder / (hashlib.sha256(incoming.encode()).hexdigest() + ".yar")
    CUSTOM.parent.mkdir(mode=0o750, parents=True, exist_ok=True)
    if (CUSTOM.parent.resolve() != CUSTOM.parent.absolute()
            or CUSTOM.parent.resolve().is_relative_to("/investigation")):
        raise ValueError("Unsafe YARA rule store")
    lock_fd = os.open(CUSTOM.parent / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(lock_fd, "rb") as lock:
        _check_lock(lock.fileno())
        fcntl.flock(lock, fcntl.LOCK_EX)
        _recover_transaction()
        if target.exists():
            raise ValueError("This YARA source is already imported")
        standard, deep = active_custom("standard"), active_custom("deep")
        candidate = (standard if profile == "standard" else deep) + "\n" + incoming + "\n"
        if len(candidate.encode("utf-8")) > MAX_BYTES:
            raise ValueError("Combined custom rules exceed size limit")
        log(f"[INFO] Validating import {path.name} ({profile}, {len(incoming.encode())} bytes)")
        official = _read(OFFICIAL)
        if profile == "standard":
            _compile(official, candidate, "standard")
            _compile(official, candidate + "\n" + deep, "deep")
        else:
            _compile(official, standard + "\n" + candidate, "deep")
        paths = [target, target.with_suffix(".name")]
        _begin_transaction(paths)
        fd, name = tempfile.mkstemp(dir=CUSTOM.parent, prefix=".rules-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(incoming)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, target)
            fd_label, label_tmp = tempfile.mkstemp(dir=folder, prefix=".name-")
            try:
                with os.fdopen(fd_label, "w", encoding="utf-8") as stream:
                    stream.write(path.name)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(label_tmp, target.with_suffix(".name"))
            finally:
                if os.path.exists(label_tmp):
                    os.unlink(label_tmp)
            profiles = prepare_profiles(log, force=True, locked=True)
            _commit_transaction(paths)
        except Exception:
            _recover_transaction()
            log("[ERROR] Import rolled back")
            raise
        finally:
            if os.path.exists(name):
                os.unlink(name)
    return {"profile": profile, "custom_path": str(target), "profiles": profiles}


def export_rules():
    """Return custom source for a frontend to save."""
    return active_custom("standard")
