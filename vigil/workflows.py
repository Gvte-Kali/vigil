"""Run and inspect bounded workflows over the saved case inventory."""

import base64
import hashlib
import json
import math
import os
import stat
from collections import Counter
from contextlib import nullcontext
from pathlib import Path
from uuid import uuid4

from . import device_manager, evidence_layout, inspection, source_index, storage


MAX_FILES = 10_000
MAX_SAMPLE = 64 * 1024**2
CHUNK = 1024**2


def live_mount(context):
    matches = [
        item for item in device_manager.status() if item["mountpoint"] == context["mountpoint"]
    ]
    if len(matches) != 1 or not matches[0]["verified"] or any(
        matches[0].get(key) != context[key] for key in source_index.MOUNT_FIELDS
    ):
        raise ValueError("the inventoried read-only mount has changed or is no longer available")
    root = Path(context["mountpoint"])
    if not root.is_relative_to("/investigation"):
        raise ValueError("invalid investigation mount")
    return root, context["mount_id"]


def measure_entropy(file, context, sample_bytes):
    """Measure a prefix without reading past the size recorded in the census."""
    root, mount_id = live_mount(context)
    path = root / os.fsdecode(file["relative_path"])
    with inspection.open_evidence_path(path, root, mount_id) as descriptor:
        if inspection.unique_mount_id(descriptor) != context["unique_mount_id"]:
            raise ValueError("the inventoried mount instance has changed")
        expected = file["size"]
        if expected is None or os.fstat(descriptor).st_size != expected:
            return ("changed", 0, None, "file size differs from inventory")
        target = min(expected, sample_bytes) if sample_bytes else expected
        counts = Counter()
        read = 0
        with open(f"/proc/self/fd/{descriptor}", "rb", buffering=0) as stream:
            before = storage.file_identity(os.fstat(stream.fileno()))
            while read < target:
                block = stream.read(min(CHUNK, target - read))
                if not block:
                    break
                counts.update(block)
                read += len(block)
            after = storage.file_identity(os.fstat(stream.fileno()))
        live_mount(context)
        if read != target or before != after:
            return ("changed", read, None, "file changed during measurement")
        return entropy_finding(counts, read)


def entropy_finding(counts, read):
    if not read:
        return ("empty", 0, None, None)
    value = -sum((count / read) * math.log2(count / read) for count in counts.values())
    return ("measured", read, min(8.0, max(0.0, value)), None)


def measure_copy(custody, relative, expected_size, expected_digest, sample_bytes):
    """Hash the whole copy and measure the selected bytes from the same descriptor."""
    with evidence_layout.copy_parent(custody, relative) as (parent, name):
        flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(name, flags, dir_fd=parent), "rb", buffering=0) as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or stat.S_IMODE(before.st_mode) != 0o400:
                raise ValueError("invalid local evidence copy")
            if before.st_size != expected_size:
                return ("changed", 0, None, "evidence copy size does not match custody record")
            digest, counts = hashlib.sha256(), Counter()
            remaining = expected_size
            measured = min(expected_size, sample_bytes) if sample_bytes else expected_size
            while remaining:
                block = stream.read(min(CHUNK, remaining))
                if not block:
                    break
                digest.update(block)
                prefix = min(len(block), max(0, measured - (expected_size - remaining)))
                counts.update(block[:prefix])
                remaining -= len(block)
            after = os.fstat(stream.fileno())
            current = os.stat(name, dir_fd=parent, follow_symlinks=False)
            if (remaining or digest.hexdigest() != expected_digest
                    or storage.file_identity(before) != storage.file_identity(after)
                    or storage.file_identity(before) != storage.file_identity(current)):
                return ("changed", 0, None, "evidence copy does not match custody record")
            return entropy_finding(counts, measured)


def select_files(connection, key, *, partition, prefix, paths):
    snapshot = connection.execute(
        "SELECT status FROM index_snapshots WHERE case_id = ? AND source_id = ? AND id = ?", key,
    ).fetchone()
    if snapshot is None or snapshot["status"] == "failed":
        raise ValueError("no usable index snapshot in this case")
    conditions = ["case_id = ?", "source_id = ?", "snapshot_id = ?"]
    parameters = list(key)
    if partition is not None:
        if connection.execute(
            """SELECT 1 FROM index_snapshot_partitions
               WHERE case_id = ? AND source_id = ? AND snapshot_id = ? AND partition_id = ?""",
            (*key, partition),
        ).fetchone() is None:
            raise ValueError("partition is outside this snapshot")
        conditions.append("partition_id = ?")
        parameters.append(partition)
    if prefix is not None:
        folder = prefix + b"/"
        conditions.extend(("relative_path >= ?", "relative_path < ?"))
        parameters.extend((folder, prefix + b"0"))
    if paths:
        placeholders = ", ".join("?" for _ in paths)
        conditions.append(f"relative_path IN ({placeholders})")
        parameters.extend(paths)
    files = connection.execute(
        f"""SELECT partition_id, relative_path, size FROM indexed_files
            WHERE {' AND '.join(conditions)}
            ORDER BY partition_id, relative_path LIMIT ?""", (*parameters, MAX_FILES + 1),
    ).fetchall()
    if len(files) > MAX_FILES:
        raise ValueError("select a narrower scope (maximum 10,000 indexed files per run)")
    if paths and set(paths) != {file["relative_path"] for file in files}:
        raise ValueError("a selected file is outside this snapshot")
    return files, snapshot["status"]


def run_entropy(state, case_id, source_id, snapshot_id, operator, *, sample_bytes=CHUNK,
                partition=None, prefix=None, paths=(), progress=None):
    if not 0 <= sample_bytes <= MAX_SAMPLE:
        raise ValueError("invalid entropy sample size")
    if prefix is not None and paths:
        raise ValueError("select either a directory or explicit files")
    paths = tuple(dict.fromkeys(paths))
    if len(paths) > 256:
        raise ValueError("select at most 256 explicit paths")
    for path in (prefix, *paths):
        if path is not None and (b"\0" in path or any(
            part in (b"", b".", b"..") for part in path.split(b"/")
        )):
            raise ValueError("invalid relative scope")
    # Keep destructive case operations and device changes out of the read window.
    with device_manager.device_lease(shared=True):
        return _run_entropy(state, (case_id, source_id, snapshot_id), operator, sample_bytes,
                            partition, prefix, paths, progress)


def _run_entropy(state, key, operator, sample_bytes, partition, prefix, paths, progress):
    case_id, source_id, snapshot_id = key
    session = source_index.mount_session()
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        files, coverage = select_files(connection, key, partition=partition, prefix=prefix, paths=paths)
        bindings = {row["partition_id"]: json.loads(row["context"]) for row in connection.execute(
            """SELECT partition_id, context FROM local_index_mounts
               WHERE case_id = ? AND source_id = ? AND snapshot_id = ? AND session = ?""",
            (*key, session),
        )}
        parameters = json.dumps({
            "sample_bytes": sample_bytes, "partition": partition, "inventory_status": coverage,
            "prefix_base64": base64.b64encode(prefix).decode() if prefix is not None else None,
            "paths_base64": [base64.b64encode(path).decode() for path in paths],
        })
        run_id = start_run(connection, key, operator, len(files), parameters)
    blocked = any(file["partition_id"] not in bindings for file in files) or not bindings
    return execute_run(
        state, key, operator, run_id, files, coverage, progress,
        lambda file: measure_entropy(file, bindings[file["partition_id"]], sample_bytes),
        blocked="no live mount binding for this saved inventory" if blocked else None,
    )


def run_evidence_entropy(state, case_id, evidence_ids, operator, *, sample_bytes=CHUNK, progress=None):
    if not 0 <= sample_bytes <= MAX_SAMPLE:
        raise ValueError("invalid entropy sample size")
    identifiers = tuple(dict.fromkeys(evidence_ids))
    if not 1 <= len(identifiers) <= 64:
        raise ValueError("select between 1 and 64 evidence copies")
    source_id, snapshot_id, partition_id = (uuid4().hex for _ in range(3))
    key = case_id, source_id, snapshot_id
    copies = {}
    files = []
    with device_manager.device_lease(shared=True):
        with storage.database(state) as connection:
            storage.require_active_case(connection, case_id)
            custody = storage.case_storage_directory(state, case_id, connection=connection)
            for identifier in identifiers:
                row = connection.execute(
                    """SELECT e.size, e.sha256, c.relative_path FROM evidence e LEFT JOIN evidence_copies c
                       ON c.evidence_id = e.id AND c.case_id = e.case_id
                       WHERE e.case_id = ? AND e.id = ?""", (case_id, identifier),
                ).fetchone()
                if row is None:
                    raise ValueError("evidence belongs to another case or is unavailable")
                raw = identifier.encode("ascii")
                relative = row["relative_path"] or evidence_layout.legacy_path(identifier)
                copies[raw] = (relative, row["size"], row["sha256"])
                files.append({"partition_id": partition_id, "relative_path": raw, "size": row["size"]})
            parameters = json.dumps({
                "sample_bytes": sample_bytes, "inventory_status": "complete",
                "evidence_sha256": {raw.decode("ascii"): item[2] for raw, item in copies.items()},
            })
            now = storage.utc_now()
            connection.execute("INSERT INTO sources VALUES (?, ?, 'evidence_copy', ?)", (case_id, source_id, now))
            connection.execute("INSERT INTO index_snapshots VALUES (?, ?, ?, 2, 'complete', ?, NULL)", (*key, now))
            connection.execute(
                "INSERT INTO source_partitions (case_id, source_id, id) VALUES (?, ?, ?)",
                (case_id, source_id, partition_id),
            )
            connection.execute("INSERT INTO index_snapshot_partitions VALUES (?, ?, ?, ?)", (*key, partition_id))
            connection.executemany("INSERT INTO indexed_files VALUES (?, ?, ?, ?, ?, ?, NULL)", (
                (*key, partition_id, file["relative_path"], file["size"]) for file in files
            ))
            run_id = start_run(connection, key, operator, len(files), parameters)
        return execute_run(
            state, key, operator, run_id, files, "complete", progress,
            lambda file: measure_copy(custody, *copies[file["relative_path"]], sample_bytes),
        )


def start_run(connection, key, operator, count, parameters):
    if len(parameters) > 8192:
        raise ValueError("selection exceeds the stored workflow parameter limit")
    case_id, source_id, snapshot_id = key
    run_id = uuid4().hex
    connection.execute(
        """INSERT INTO workflow_runs VALUES (?, ?, ?, ?, 'entropy.shannon', 1, ?, ?, NULL,
                                              'running', ?, ?, NULL)""",
        (case_id, run_id, source_id, snapshot_id, operator, storage.utc_now(), count, parameters),
    )
    storage.audit(connection, operator, case_id, "workflow.start", {"run_id": run_id})
    return run_id


def execute_run(state, key, operator, run_id, files, coverage, progress, measure, *, blocked=None):
    case_id, source_id, snapshot_id = key
    result, diagnostic = ("partial" if coverage == "partial" else "completed"), None
    try:
        if blocked:
            result, diagnostic = "blocked", blocked
        else:
            for index, file in enumerate(files, 1):
                try:
                    finding = measure(file)
                except (OSError, ValueError) as error:
                    finding = ("inaccessible", 0, None, str(error))
                with storage.database(state) as connection:
                    storage.require_active_case(connection, case_id)
                    connection.execute(
                        "INSERT INTO workflow_findings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (case_id, run_id, source_id, snapshot_id, file["partition_id"],
                         file["relative_path"], *finding),
                    )
                if finding[0] in ("changed", "inaccessible"):
                    result = "partial"
                if progress is not None:
                    progress(index, len(files))
    except KeyboardInterrupt:
        result, diagnostic = "cancelled", "interrupted by operator"
    except Exception as error:
        result, diagnostic = "failed", str(error)
        raise
    finally:
        with storage.database(state) as connection:
            connection.execute(
                """UPDATE workflow_runs SET status = ?, ended_at = ?, diagnostic = ?
                   WHERE case_id = ? AND id = ? AND status = 'running'""",
                (result, storage.utc_now(), diagnostic, case_id, run_id),
            )
            storage.audit(connection, operator, case_id, "workflow.finish", {
                "run_id": run_id, "status": result,
            })
    return show_run(state, case_id, run_id)


def show_run(state, case_id, run_id, *, connection=None):
    with (storage.database(state) if connection is None else nullcontext(connection)) as connection:
        storage.require_active_case(connection, case_id)
        row = connection.execute(
            """SELECT w.*, s.inventory_sha256 FROM workflow_runs w
               JOIN index_snapshots s ON s.case_id = w.case_id AND s.source_id = w.source_id
                    AND s.id = w.snapshot_id WHERE w.case_id = ? AND w.id = ?""", (case_id, run_id),
        ).fetchone()
        if row is None:
            raise ValueError("unknown workflow run in this case")
        run = dict(row)
        run["parameters"] = json.loads(run["parameters"])
        run["findings"] = []
        for record in connection.execute(
            """SELECT f.partition_id, f.relative_path, f.state, f.bytes_read, f.value, f.diagnostic, i.size
               FROM workflow_findings AS f JOIN indexed_files AS i
               USING (case_id, source_id, snapshot_id, partition_id, relative_path)
               WHERE f.case_id = ? AND f.run_id = ? ORDER BY f.partition_id, f.relative_path""",
            (case_id, run_id),
        ):
            finding = dict(record)
            raw = finding.pop("relative_path")
            finding["path_base64"] = base64.b64encode(raw).decode("ascii")
            finding["path"] = display_path(raw)
            finding["unit"] = "bits/byte"
            evidence_digest = run["parameters"].get("evidence_sha256", {}).get(os.fsdecode(raw))
            if evidence_digest is not None:
                finding["evidence_sha256"] = evidence_digest
            run["findings"].append(finding)
        run["qualifications"] = []
        for event in connection.execute(
            """SELECT operators.name AS operator, audit.timestamp, audit.details, archive_events.provenance
               FROM audit JOIN operators ON operators.id = audit.operator_id
               LEFT JOIN archive_events USING (sequence)
               WHERE audit.case_id = ? AND audit.action = 'workflow.qualify' ORDER BY audit.sequence""",
            (case_id,),
        ):
            try:
                detail = json.loads(event["details"])
            except (ValueError, RecursionError):
                continue
            if (not isinstance(detail, dict) or detail.get("run_id") != run_id
                    or not isinstance(detail.get("assessment"), str)):
                continue
            provenance = json.loads(event["provenance"]) if event["provenance"] else {}
            run["qualifications"].append({
                "operator": provenance.get("operator", event["operator"]),
                "time": event["timestamp"], "assessment": detail["assessment"],
                "evidence_id": provenance.get("workflow_evidence_id", detail.get("evidence_id")),
            })
        return run


def display_path(raw):
    return "".join(char if char.isprintable() and char != "\\" else ascii(char)[1:-1]
                   for char in os.fsdecode(raw))


def list_runs(state, case_id):
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        return [dict(row) for row in connection.execute(
            """SELECT id, source_id, snapshot_id, engine, status, planned, started_at, ended_at
               FROM workflow_runs WHERE case_id = ? ORDER BY started_at DESC, id""", (case_id,),
        )]


def qualify_run(state, case_id, run_id, operator, assessment, *, evidence_id=None):
    if not assessment.strip() or len(assessment) > 4000:
        raise ValueError("assessment must contain 1 to 4,000 characters")
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        row = connection.execute(
            "SELECT status FROM workflow_runs WHERE case_id = ? AND id = ?", (case_id, run_id),
        ).fetchone()
        if row is None or row["status"] == "running":
            raise ValueError("unknown or unfinished workflow run in this case")
        if evidence_id is not None and connection.execute(
            "SELECT 1 FROM evidence WHERE case_id = ? AND id = ?", (case_id, evidence_id),
        ).fetchone() is None:
            raise ValueError("evidence belongs to another case or is unavailable")
        storage.audit(connection, operator, case_id, "workflow.qualify", {
            "run_id": run_id, "assessment": assessment, "evidence_id": evidence_id,
        })


def recover_run(state, case_id, run_id, operator):
    """Finalize a run whose process exited before it could record an outcome."""
    with device_manager.device_lease(), storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        result = connection.execute(
            """UPDATE workflow_runs SET status = 'failed', ended_at = ?, diagnostic = ?
               WHERE case_id = ? AND id = ? AND status = 'running'""",
            (storage.utc_now(), "worker terminated before finalization", case_id, run_id),
        )
        if result.rowcount != 1:
            raise ValueError("no unfinished workflow run with that identifier")
        storage.audit(connection, operator, case_id, "workflow.recover", {"run_id": run_id})
