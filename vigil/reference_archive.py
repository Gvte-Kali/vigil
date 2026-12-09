"""Portable references for committed module artifacts and frozen reports."""
import json
import re
from datetime import datetime

from .module_artifacts import relative_path
from .module_store import TERMINAL

ID = re.compile(r"[0-9a-f]{32}")
HEX = re.compile(r"[0-9a-f]{64}")
PREFIX = "resultats/module-artifacts/"


def export_references(connection, case_id):
    artifacts = [dict(row) for row in connection.execute(
        """SELECT run_id,id,name,size,sha256,created_at FROM module_artifacts
           WHERE case_id=? ORDER BY id""", (case_id,))]
    reports = []
    for row in connection.execute(
        """SELECT id,kind,plan_id,operator,created_at,renderer_version,language,context
           FROM module_reports WHERE case_id=? ORDER BY id""", (case_id,)):
        report = dict(row)
        report["items"] = [dict(item) for item in connection.execute(
            """SELECT run_id,qualifications,notice FROM module_report_items
               WHERE case_id=? AND report_id=? ORDER BY position""", (case_id,row["id"]))]
        reports.append(report)
    return {"artifacts": artifacts, "reports": reports}


def artifact_member(row):
    return "resultats/" + relative_path(row["run_id"], row["id"]).as_posix()


def text(value, maximum):
    return isinstance(value, str) and 0 < len(value) <= maximum and "\0" not in value


def date(value):
    return text(value, 100) and datetime.fromisoformat(value).tzinfo is not None


def restore_references(graph, runs, plans, files, connection=None, case_id=None):
    """Check all relationships and exact artifact bytes before inserting references."""
    try:
        if not isinstance(graph, dict) or set(graph) != {"artifacts", "reports"}:
            raise ValueError("invalid module reference graph")
        if not all(isinstance(graph[key], list) for key in graph):
            raise ValueError("invalid module reference lists")
        run_map = {row["id"]: row for row in runs}
        plan_map = {row["id"]: row for row in plans}
        seen, members = set(), set()
        for row in graph["artifacts"]:
            identifier, run_id = row["id"], row["run_id"]
            member = artifact_member(row)
            if (identifier in seen or run_id not in run_map or not text(row["name"], 160)
                    or not row["name"].isprintable() or type(row["size"]) is not int
                    or not 0 <= row["size"] < 2**63 or not HEX.fullmatch(row["sha256"])
                    or not date(row["created_at"]) or files.get(member) != (row["sha256"], row["size"])):
                raise ValueError("invalid artifact reference or content")
            seen.add(identifier)
            members.add(member)
            if connection is not None:
                connection.execute("INSERT INTO module_artifacts VALUES (?,?,?,?,?,?,?)",
                                   (case_id,run_id,identifier,row["name"],row["size"],row["sha256"],row["created_at"]))
        if members != {name for name in files if name.startswith(PREFIX)}:
            raise ValueError("unreferenced artifact archive content")
        seen.clear()
        for report in graph["reports"]:
            identifier, kind, plan_id = report["id"],report["kind"],report["plan_id"]
            if (not ID.fullmatch(identifier) or identifier in seen or kind not in ("selected","workflow")
                    or not text(report["operator"],512) or not date(report["created_at"])
                    or not text(report["renderer_version"],128) or report["language"] not in ("fr","en")
                    or not isinstance(report["items"],list) or len(report["items"]) > 4096
                    or (kind == "workflow") != (plan_id is not None)):
                raise ValueError("invalid frozen report reference")
            seen.add(identifier)
            context = json.loads(report["context"])
            if not isinstance(context,dict) or not text(context.get("case_name"),512):
                raise ValueError("invalid report context")
            ids = [item["run_id"] for item in report["items"]]
            if len(set(ids)) != len(ids) or any(run not in run_map for run in ids):
                raise ValueError("invalid report run references")
            if kind == "selected" and not ids:
                raise ValueError("empty selected report")
            if kind == "workflow" and (plan_id not in plan_map or ids != plan_map[plan_id]["runs"]):
                raise ValueError("report differs from frozen workflow")
            if connection is not None:
                connection.execute("INSERT INTO module_reports VALUES (?,?,?,?,?,?,?,?,?)",
                                   (case_id,identifier,kind,plan_id,report["operator"],report["created_at"],
                                    report["renderer_version"],report["language"],report["context"]))
            budget = 16 * 1024**2
            for position,item in enumerate(report["items"],1):
                run = run_map[item["run_id"]]
                if run["state"] not in TERMINAL or item["notice"] is not None:
                    raise ValueError("invalid report item")
                encoded = item["qualifications"]
                budget -= len(encoded.encode())
                if budget < 0:
                    raise ValueError("report qualifications exceed limit")
                qualifications = json.loads(encoded)
                if not isinstance(qualifications,list):
                    raise ValueError("invalid report qualifications")
                for event in qualifications:
                    if (type(event["position"]) is not int or not 1 <= event["position"] <= len(run["results"])
                            or not text(event["assessment"],4000) or not text(event["operator"],512)
                            or not date(event["timestamp"]) or not isinstance(event["origin"],dict)
                            or not ID.fullmatch(event["origin"]["case_id"])
                            or type(event["origin"]["sequence"]) is not int or event["origin"]["sequence"] < 1):
                        raise ValueError("invalid frozen qualification")
                if connection is not None:
                    connection.execute("INSERT INTO module_report_items VALUES (?,?,?,?,?,?)",
                                       (case_id,identifier,position,item["run_id"],encoded,None))
    except (KeyError,TypeError,AttributeError,RecursionError,OverflowError) as error:
        raise ValueError("invalid module reference graph") from error
