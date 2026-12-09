"""Case-scoped, portable presets for the indexed entropy workflow."""

import json
import os
from pathlib import Path
from uuid import uuid4

from . import storage, workflows
from .case_import import open_regular
from .destination import writable_destination


MAX_DOCUMENT = 16_384


def parse_preset(text):
    if len(text.encode("utf-8")) > MAX_DOCUMENT:
        raise ValueError("preset exceeds the size limit")
    try:
        document = json.loads(text)
    except RecursionError as error:
        raise ValueError("preset is too deeply nested") from error
    if not isinstance(document, dict) or set(document) != {"version", "name", "directory", "steps"}:
        raise ValueError("expected version, name, directory and steps")
    if type(document["version"]) is not int or document["version"] != 1:
        raise ValueError("unsupported preset version")
    name = document["name"]
    if not isinstance(name, str) or not name.strip() or len(name) > 120 or not name.isprintable():
        raise ValueError("invalid preset name")
    directory = document["directory"]
    if directory is not None and (not isinstance(directory, str) or len(directory) > 1024
                                  or "\0" in directory
                                  or any(part in ("", ".", "..") for part in directory.split("/"))):
        raise ValueError("invalid relative directory scope")
    steps = document["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= 8:
        raise ValueError("select between one and eight steps")
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"engine", "sample_bytes"}:
            raise ValueError("expected an engine and sample size for each step")
        if step["engine"] != "entropy.shannon":
            raise ValueError("engine unavailable for workflow presets")
        size = step["sample_bytes"]
        if type(size) is not int or not 0 <= size <= workflows.MAX_SAMPLE:
            raise ValueError("invalid entropy sample size")
    return document


def read_portable(path):
    with open_regular(path) as stream:
        return parse_preset(stream.read(MAX_DOCUMENT + 1).decode("utf-8"))


def write_portable(path, document):
    path = Path(path)
    directory = writable_destination(path.parent).path
    name = path.name
    if not name or name in (".", ".."):
        raise ValueError("invalid preset filename")
    data = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    parse_preset(data.decode("utf-8"))
    parent = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    temp = f".vigil-preset-{uuid4().hex}"
    try:
        writable_destination(directory, fd=parent)
        descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=parent)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.link(temp, name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
        finally:
            os.unlink(temp, dir_fd=parent)
    finally:
        os.close(parent)


def _revisions(connection, case_id):
    storage.require_active_case(connection, case_id)
    rows = connection.execute(
        """SELECT details FROM audit WHERE case_id = ? AND action = 'workflow.preset.save'
           ORDER BY sequence""", (case_id,),
    )
    revisions = {}
    for row in rows:
        try:
            event = json.loads(row["details"])
            identifier, revision = event["id"], event["revision"]
            if (not isinstance(identifier, str) or len(identifier) != 32
                    or any(char not in "0123456789abcdef" for char in identifier)
                    or type(revision) is not int or revision < 1):
                continue
            document = parse_preset(json.dumps(event["preset"], ensure_ascii=False))
        except (ValueError, KeyError, TypeError, RecursionError):
            continue
        revisions.setdefault(identifier, {})[revision] = document
    return revisions


def list_presets(state, case_id, *, all_revisions=False):
    with storage.database(state) as connection:
        return [
            {"id": identifier, "revision": revision, "preset": versions[revision]}
            for identifier, versions in _revisions(connection, case_id).items()
            for revision in (sorted(versions) if all_revisions else (max(versions),))
        ]


def save_preset(state, case_id, operator, text, *, identifier=None, revision=None):
    document = parse_preset(text)
    with storage.database(state) as connection:
        revisions = _revisions(connection, case_id)
        if identifier is None:
            identifier, number = uuid4().hex, 1
        else:
            if identifier not in revisions or max(revisions[identifier]) != revision:
                raise ValueError("preset revision has changed or is unavailable")
            number = revision + 1
        event = {"id": identifier, "revision": number, "preset": document}
        storage.audit(connection, operator, case_id, "workflow.preset.save", event)
    return event


def get_preset(state, case_id, identifier, revision):
    with storage.database(state) as connection:
        version = _revisions(connection, case_id).get(identifier, {}).get(revision)
        if version is None:
            raise ValueError("preset revision is unavailable")
        return version


def run_preset(state, case_id, identifier, revision, source_id, snapshot_id, operator, *, progress=None):
    document = get_preset(state, case_id, identifier, revision)
    prefix = os.fsencode(document["directory"]) if document["directory"] is not None else None
    plan = uuid4().hex
    result = {"id": plan, "preset_id": identifier, "revision": revision, "steps": [], "status": "completed"}
    key = case_id, source_id, snapshot_id
    with storage.database(state) as connection:
        workflows.select_files(connection, key, partition=None, prefix=prefix, paths=())
        storage.audit(connection, operator, case_id, "workflow.plan.start", {
            "id": plan, "preset_id": identifier, "revision": revision,
            "source_id": source_id, "snapshot_id": snapshot_id,
        })
    try:
        for index, step in enumerate(document["steps"], 1):
            run = workflows.run_entropy(state, *key, operator, sample_bytes=step["sample_bytes"], prefix=prefix)
            row = {"step": index, "run_id": run["id"], "status": run["status"]}
            result["steps"].append(row)
            with storage.database(state) as connection:
                storage.audit(connection, operator, case_id, "workflow.plan.step", {"id": plan, **row})
            if progress is not None:
                progress(index, len(document["steps"]))
            if run["status"] in ("blocked", "cancelled"):
                result["status"] = run["status"]
                break
            if run["status"] == "partial":
                result["status"] = "partial"
    except KeyboardInterrupt:
        result["status"] = "cancelled"
    except Exception:
        result["status"] = "failed"
        raise
    finally:
        with storage.database(state) as connection:
            storage.audit(connection, operator, case_id, "workflow.plan.finish", result)
    return result


def list_global_presets(state):
    """Reusable definitions are local configuration, not case evidence."""
    with storage.database(state) as connection:
        connection.execute("""CREATE TABLE IF NOT EXISTS global_workflow_presets (
            id TEXT NOT NULL, revision INTEGER NOT NULL CHECK (revision > 0),
            operator TEXT NOT NULL, created_at TEXT NOT NULL, document TEXT NOT NULL,
            PRIMARY KEY (id, revision))""")
        return [{"id": row["id"], "revision": row["revision"],
                 "preset": parse_preset(row["document"])}
                for row in connection.execute("""SELECT * FROM global_workflow_presets
                    ORDER BY id, revision""")]


def save_global_preset(state, operator, text, *, identifier=None, revision=None):
    document = parse_preset(text)
    list_global_presets(state)
    with storage.database(state) as connection:
        storage.register_operator(connection, operator)
        if identifier is None:
            identifier, number = uuid4().hex, 1
        else:
            latest = connection.execute(
                "SELECT max(revision) FROM global_workflow_presets WHERE id = ?", (identifier,)
            ).fetchone()[0]
            if latest is None or latest != revision:
                raise ValueError("preset revision has changed or is unavailable")
            number = revision + 1
        connection.execute("INSERT INTO global_workflow_presets VALUES (?, ?, ?, ?, ?)",
                           (identifier, number, operator, storage.utc_now(),
                            json.dumps(document, ensure_ascii=False)))
    return {"id": identifier, "revision": number, "preset": document}


def attach_global_preset(state, case_id, operator, identifier, revision):
    """Freeze a portable definition in the case audit before running it."""
    row = next((row for row in list_global_presets(state)
                if row["id"] == identifier and row["revision"] == revision), None)
    if row is None:
        raise ValueError("global preset revision is unavailable")
    with storage.database(state) as connection:
        versions = _revisions(connection, case_id)
        # Reuse an identical frozen revision; never overwrite a local definition.
        existing = versions.get(identifier, {}).get(revision)
        if existing == row["preset"]:
            return row
        if existing is not None:
            identifier = uuid4().hex
        event = {"id": identifier, "revision": revision, "preset": row["preset"]}
        storage.audit(connection, operator, case_id, "workflow.preset.save", event)
    return event
