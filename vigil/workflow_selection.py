"""Shared conservative selection over the persisted Shannon pilot."""

import json
from datetime import datetime, timezone

from . import storage


def finished_at(row):
    try:
        value = datetime.fromisoformat(row["ended_at"])
        return value.astimezone(timezone.utc) if value.tzinfo is not None else None
    except (ValueError, TypeError, OverflowError):
        return None


def comparison_key(row):
    # The same case-owned, digest-bearing snapshot is required. Similar paths,
    # different observations of a device and copied evidence are never merged.
    if (row["engine"] != "entropy.shannon" or row["source_kind"] != "block"
            or not row["inventory_sha256"] or finished_at(row) is None):
        return ("run", row["id"])
    try:
        parameters = json.loads(row["parameters"])
        required = {"sample_bytes", "partition", "prefix_base64", "paths_base64", "inventory_status"}
        if not isinstance(parameters, dict) or set(parameters) != required:
            return ("run", row["id"])
        paths = parameters["paths_base64"]
        if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
            return ("run", row["id"])
        parameters["paths_base64"] = sorted(set(paths))
        encoded = json.dumps(parameters, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (ValueError, TypeError, RecursionError):
        return ("run", row["id"])
    return ("snapshot", row["engine"], row["engine_version"], row["source_id"], row["snapshot_id"], encoded)


def ordering(row):
    timestamp = finished_at(row)
    return (timestamp is not None, timestamp, row["id"])


def select(rows):
    groups = {}
    for row in rows:
        groups.setdefault(comparison_key(row), []).append(row)
    selected = []
    for attempts in groups.values():
        attempts.sort(key=ordering, reverse=True)
        latest = attempts[0]
        kept = next((row for row in attempts if row["status"] == "completed"), None)
        if kept is None:
            kept = next((row for row in attempts if row["has_findings"]), latest)
        notice = None
        if latest["id"] != kept["id"]:
            notice = {key: latest[key] for key in ("id", "status", "ended_at", "diagnostic")}
            if not notice["diagnostic"]:
                notice["diagnostic"] = latest.get("finding_diagnostic")
        selected.append({**kept, "newer_attempt": notice})
    return sorted(selected, key=ordering, reverse=True)


def case_selection(connection, case_id):
    storage.require_active_case(connection, case_id)
    rows = [dict(row) for row in connection.execute(
        """SELECT w.*, s.kind AS source_kind, i.inventory_sha256,
                  EXISTS(SELECT 1 FROM workflow_findings f
                         WHERE f.case_id = w.case_id AND f.run_id = w.id) AS has_findings,
                  (SELECT f.diagnostic FROM workflow_findings f
                   WHERE f.case_id = w.case_id AND f.run_id = w.id AND f.diagnostic IS NOT NULL
                   ORDER BY f.partition_id, f.relative_path LIMIT 1) AS finding_diagnostic
           FROM workflow_runs w
           JOIN sources s ON s.case_id = w.case_id AND s.id = w.source_id
           JOIN index_snapshots i ON i.case_id = w.case_id AND i.source_id = w.source_id AND i.id = w.snapshot_id
           WHERE w.case_id = ? AND w.status <> 'running'""", (case_id,),
    )]
    return select(rows)
