"""Conservative generic selection over terminal persisted module runs.

A comparison key is valid only when issued by the Core's verified scope
resolver. Opaque references alone are not proof of identical input.
"""
import json
from . import storage
from .workflow_selection import finished_at, ordering

MAX_RUNS = 4096


def select(rows, *, verified_keys=None):
    """Select current runs without deleting history.

    verified_keys maps run IDs to trusted, canonical scope identities.
    Without such evidence every run is retained separately. M3 must
    establish these identities; never derive them from worker output.
    """
    verified_keys = verified_keys or {}
    groups = {}
    for original in rows:
        row = dict(original)
        if row["state"] == "running":
            continue
        identity = verified_keys.get(row["id"])
        key = ("run", row["id"])
        if isinstance(identity, str) and identity and finished_at(row) is not None:
            try:
                # Preserve all parameters and provenance conservatively until
                # module-specific semantic equivalence is declared and tested.
                canonical = lambda name: json.dumps(json.loads(row[name]), sort_keys=True,
                                                     separators=(",", ":"), allow_nan=False)
                key = ("verified", row["case_id"], row["module_id"], row["module_version"],
                       identity, canonical("manifest"), canonical("parameters"), canonical("provenance"))
            except (TypeError, ValueError, RecursionError):
                pass
        groups.setdefault(key, []).append(row)
    result = []
    for attempts in groups.values():
        attempts.sort(key=ordering, reverse=True)
        latest = attempts[0]
        kept = next((row for row in attempts if row["state"] == "completed"), None)
        if kept is None:
            kept = next((row for row in attempts if row["has_findings"]), latest)
        notice = None
        if latest["id"] != kept["id"]:
            notice = {key: latest[key] for key in ("id", "state", "ended_at", "diagnostic")}
        result.append({**kept, "newer_attempt": notice, "attempt_count": len(attempts)})
    return sorted(result, key=ordering, reverse=True)


def case_selection(connection, case_id):
    """Read terminal runs in a consistent transaction; fail on a large selection.

    No persistent verified identity is available yet. Do not silently merge
    historical runs or assume an archive can authorize new source access.
    """
    storage.require_active_case(connection, case_id)
    rows = [dict(row) for row in connection.execute(
        """SELECT r.id,r.case_id,r.module_id,r.module_version,r.manifest,r.scope,
                  r.parameters,r.provenance,r.started_at,r.ended_at,r.state,
                  EXISTS(SELECT 1 FROM module_results f WHERE f.case_id=r.case_id AND f.run_id=r.id) AS has_findings,
                  (SELECT f.diagnostic FROM module_results f WHERE f.case_id=r.case_id AND f.run_id=r.id
                   AND f.diagnostic IS NOT NULL ORDER BY f.position LIMIT 1) AS diagnostic
           FROM module_runs r WHERE r.case_id=? AND r.state <> 'running'
           ORDER BY r.id LIMIT ?""", (case_id, MAX_RUNS+1))]
    if len(rows) > MAX_RUNS:
        raise ValueError("case selection exceeds run limit; select a smaller scope")
    return select(rows)
