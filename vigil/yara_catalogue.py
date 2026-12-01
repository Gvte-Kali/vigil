"""YARA provenance and maintenance of retired local catalogues."""
import os
import stat
import re
import fcntl

if __package__:
    from .yara_manager import CUSTOM
else:
    from yara_manager import CUSTOM

STORE = CUSTOM.parent / "catalogue"
# Known namespaces remain readable in historical reports and safe to purge locally.
SOURCES = ("reversinglabs", "signature-base", "elastic", "jpcert", "volexity",
           "community", "bart-blaze", "atr", "mandiant")


def namespace_origin(namespace):
    """Decode the exact collection and source digest used by the compiler."""
    if namespace in {"vigil", "custom"}:
        return {"collection": namespace, "source_sha256": None}
    for key in (*SOURCES, "eset"):
        prefix = key.replace("-", "_") + "_"
        if namespace.startswith(prefix):
            digest = namespace[len(prefix):]
            if re.fullmatch(r"[0-9a-f]{64}", digest):
                return {"collection": key, "source_sha256": digest}
    return {"collection": "unknown", "source_sha256": None}


def catalogue_entries():
    """Return one row per local rule, plus any custom inventory diagnostic."""
    if __package__:
        from .yara_manager import bundled_manifest, custom_identifiers, disabled_collections, removed_collections, import_inventory, imported_sources, legacy_path, _custom, DEFAULT_EXTERNALS
    else:
        from yara_manager import bundled_manifest, custom_identifiers, disabled_collections, removed_collections, import_inventory, imported_sources, legacy_path, _custom, DEFAULT_EXTERNALS

    disabled = disabled_collections()
    removed = removed_collections()
    rows = [dict(identifier=identifier, profile=row["profile"], origin="bundled",
                 repository=row["repository"], active=row["repository"] not in disabled,
                 collection_state="disabled" if row["repository"] in disabled else "enabled",
                 category=row["category"], license=row["license"], revision=row["revision"])
            for row in bundled_manifest() if row["repository"] not in removed for identifier in row["ids"]]
    rows.append(dict(identifier="Vigil_EICAR_Test_File", profile="standard",
                     origin="bundled", category="test", license="", revision="", repository="Gvte-Kali/vigil", active=True))
    try:
        for profile, identifiers in custom_identifiers().items():
            rows.extend(dict(identifier=name, profile=profile, origin="custom",
                             category="", license="", revision="", repository="", active=True) for name in identifiers)
        import yara
        diagnostics = []
        for record in import_inventory():
            if record["active"]:
                continue
            profile, key = record["profile"], record["key"]
            source = _custom(legacy_path(profile)) if key == "legacy" else imported_sources(profile, include_disabled=True)[key]
            try:
                compiled = yara.compile(source=source, includes=False, externals=DEFAULT_EXTERNALS, error_on_warning=True)
                rows.extend(dict(identifier=rule.identifier, profile=profile, origin="custom",
                                 category="", license="", revision="", repository="", active=False,
                                 filename=record["name"]) for rule in compiled)
            except yara.Error as error:
                diagnostics.append(f"{record['name']}: {error}")
        if diagnostics:
            return rows, "\n".join(diagnostics)
    except (OSError, ValueError, ImportError) as error:
        return rows, str(error)
    return rows, ""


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
