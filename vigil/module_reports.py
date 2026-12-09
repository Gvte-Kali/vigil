"""Freeze report inputs, independent of the renderer and installed engines."""
import json
from itertools import islice
from uuid import uuid4

from . import storage
from .module_store import TERMINAL

MAX_RUNS = 4096
MAX_QUALIFICATION_BYTES = 16 * 1024**2


def freeze_report(state, case_id, operator, *, kind, renderer_version, language,
                  run_ids=(), plan_id=None):
    """Freeze explicit terminal runs or an exact terminal workflow.

    Complete-report selection will be supplied by the common M4 service in the
    same transaction. Until then only explicit selected/workflow modes exist.
    """
    if kind not in ("selected", "workflow"):
        raise ValueError("complete report requires the common selection service")
    if language not in ("fr", "en") or not isinstance(renderer_version, str) or not 1 <= len(renderer_version) <= 128:
        raise ValueError("invalid renderer version or language")
    if not isinstance(operator, str) or not operator.strip():
        raise ValueError("report requires an operator")
    ids = list(islice(run_ids, MAX_RUNS + 1))
    if len(ids) > MAX_RUNS or any(not isinstance(item, str) for item in ids):
        raise ValueError("invalid report selection")
    if (kind == "workflow") != (plan_id is not None) or (kind == "workflow" and ids):
        raise ValueError("invalid workflow report selection")
    identifier = uuid4().hex
    with storage.database(state) as connection:
        case = storage.require_active_case(connection, case_id)
        context = {"case_name": case["name"]}
        details = connection.execute(
            "SELECT reference, description FROM case_details WHERE case_id = ?", (case_id,)
        ).fetchone()
        if details:
            context.update(dict(details))
        if plan_id is not None:
            plan = connection.execute("SELECT * FROM module_plans WHERE case_id = ? AND id = ?",
                                      (case_id, plan_id)).fetchone()
            if plan is None or plan["state"] not in TERMINAL:
                raise ValueError("unknown or unfinished workflow")
            context["plan"] = {key: plan[key] for key in ("id", "state", "started_at", "ended_at")}
            context["plan"]["definition"] = json.loads(plan["definition"])
            context["plan"]["scope"] = json.loads(plan["scope"])
            ids = [row[0] for row in connection.execute(
                "SELECT run_id FROM module_plan_steps WHERE case_id = ? AND plan_id = ? ORDER BY position",
                (case_id, plan_id))]
        if (not ids and kind == "selected") or len(set(ids)) != len(ids):
            raise ValueError("empty or duplicate report selection")
        for run_id in ids:
            row = connection.execute("SELECT state FROM module_runs WHERE case_id = ? AND id = ?",
                                     (case_id, run_id)).fetchone()
            if row is None or row["state"] not in TERMINAL:
                raise ValueError("unknown or unfinished module run in this case")
        qualifications = {run_id: [] for run_id in ids}
        budget = MAX_QUALIFICATION_BYTES
        for row in connection.execute(
            """SELECT audit.sequence, audit.timestamp, audit.details, operators.name,
                      archive_events.provenance
               FROM audit JOIN operators ON operators.id = audit.operator_id
               LEFT JOIN archive_events USING (sequence)
               WHERE audit.case_id = ? AND audit.action = 'module.result.qualify'
               ORDER BY audit.sequence""", (case_id,)):
            detail = json.loads(row["details"])
            if not isinstance(detail, dict) or not isinstance(detail.get("run_id"), str):
                raise ValueError("invalid qualification record")
            run_id = detail["run_id"]
            if run_id not in qualifications:
                continue
            position = detail.get("position")
            if type(position) is not int or not isinstance(detail.get("assessment"), str):
                raise ValueError("invalid qualification record")
            if connection.execute(
                "SELECT 1 FROM module_results WHERE case_id = ? AND run_id = ? AND position = ?",
                (case_id, run_id, position),
            ).fetchone() is None:
                raise ValueError("qualification references an unavailable result")
            origin = json.loads(row["provenance"]) if row["provenance"] else None
            event = {"position": position, "timestamp": row["timestamp"],
                     "operator": origin["operator"] if origin else row["name"],
                     "assessment": detail["assessment"],
                     "origin": origin or {"case_id": case_id, "sequence": row["sequence"]}}
            budget -= len(json.dumps(event, ensure_ascii=True).encode()) + 2
            if budget < 0:
                raise ValueError("report qualification snapshot exceeds limit")
            qualifications[run_id].append(event)
        connection.execute("INSERT INTO module_reports VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (case_id, identifier, kind, plan_id, operator, storage.utc_now(),
                            renderer_version, language, json.dumps(context, ensure_ascii=True)))
        connection.executemany("INSERT INTO module_report_items VALUES (?, ?, ?, ?, ?, NULL)",
                               ((case_id, identifier, i, run_id, json.dumps(qualifications[run_id], ensure_ascii=True))
                                for i, run_id in enumerate(ids, 1)))
        storage.audit(connection, operator, case_id, "module.report.freeze", {
            "report_id": identifier, "kind": kind, "run_count": len(ids),
        })
    return identifier


def read_selection(state, case_id, report_id):
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        row = connection.execute("SELECT * FROM module_reports WHERE case_id = ? AND id = ?",
                                 (case_id, report_id)).fetchone()
        if row is None:
            raise ValueError("unknown report selection in this case")
        report = dict(row)
        report["context"] = json.loads(report["context"])
        report["items"] = []
        for item in connection.execute(
            "SELECT * FROM module_report_items WHERE case_id = ? AND report_id = ? ORDER BY position",
            (case_id, report_id),
        ):
            item = dict(item)
            item["qualifications"] = json.loads(item["qualifications"])
            item["notice"] = json.loads(item["notice"]) if item["notice"] else None
            report["items"].append(item)
        return report
