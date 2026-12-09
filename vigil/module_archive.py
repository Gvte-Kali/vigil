"""Portable terminal module runs. Archive references are historical only."""

import json
import re
from datetime import datetime

from .core import Manifest
from .module_contract import InputScope
from .module_store import TERMINAL, result_rows, validate_run


def export_graph(connection, case_id, *, limit):
    # Fail closed until the portable format includes the normalized registry.
    if connection.execute(
        "SELECT 1 FROM module_run_inputs WHERE case_id=? LIMIT 1", (case_id,)
    ).fetchone():
        raise ValueError("normalized input registry requires a newer archive format")
    graph = []
    remaining = limit
    for run in connection.execute(
        """SELECT id, module_id, module_version, manifest, scope, parameters, provenance,
                  started_at, ended_at, state FROM module_runs WHERE case_id = ? ORDER BY id""", (case_id,),
    ):
        if run["state"] not in TERMINAL:
            raise ValueError("case has an unfinished module run")
        item = {**dict(run), "results": []}
        remaining -= len(json.dumps(item, ensure_ascii=True)) + 1
        for row in connection.execute(
            """SELECT schema_id, schema_version, kind, target, examined, total, payload, diagnostic
               FROM module_results WHERE case_id = ? AND run_id = ? ORDER BY position""", (case_id, run["id"]),
        ):
            finding = dict(row)
            remaining -= len(json.dumps(finding, ensure_ascii=True)) + 1
            if remaining < 0:
                raise ValueError("module graph exceeds archive manifest size limit")
            item["results"].append(finding)
        if remaining < 0:
            raise ValueError("module graph exceeds archive manifest size limit")
        graph.append(item)
    return graph


def restore_graph(graph, connection=None, case_id=None):
    """Validate with the frozen contract without locating or trusting an engine."""
    if not isinstance(graph, list) or not graph:
        raise ValueError("invalid module archive graph")
    ids = set()
    for run in graph:
        try:
            identifier = run["id"]
            if not isinstance(identifier, str) or not re.fullmatch(r"[a-f0-9]{32}", identifier) or identifier in ids:
                raise ValueError("invalid or duplicate module run ID")
            ids.add(identifier)
            if any(not isinstance(run[key], str) or len(run[key].encode()) > 65_536
                   for key in ("manifest", "scope", "parameters", "provenance")):
                raise ValueError("invalid module metadata size")
            manifest = Manifest.model_validate_json(run["manifest"])
            scope = InputScope.model_validate_json(run["scope"])
            parameters = validate_run(manifest, scope, json.loads(run["parameters"]), json.loads(run["provenance"]))
            if (run["module_id"], run["module_version"]) != (manifest.id, manifest.version):
                raise ValueError("module identity differs from manifest")
            started, ended = (datetime.fromisoformat(run[key]) for key in ("started_at", "ended_at"))
            if (started.tzinfo is None or ended.tzinfo is None or ended < started
                    or run["state"] not in TERMINAL or not isinstance(run["results"], list)):
                raise ValueError("invalid terminal module run")
            if connection is not None:
                connection.execute("INSERT INTO module_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (
                    case_id, identifier, manifest.id, manifest.version, run["manifest"], run["scope"],
                    parameters, run["provenance"], run["started_at"], run["ended_at"], run["state"],
                ))
            for position, row in enumerate(run["results"], 1):
                finding = {
                    "schema_id": row["schema_id"], "kind": row["kind"], "target": row["target"],
                    "coverage": {"examined": row["examined"], "total": row["total"]},
                    "fields": json.loads(row["payload"]),
                    "diagnostic": None if row["diagnostic"] is None else json.loads(row["diagnostic"]),
                }
                (validated,) = result_rows(manifest, scope, (finding,))
                if type(row["schema_version"]) is not int or row["schema_version"] != validated[1]:
                    raise ValueError("result schema version differs from manifest")
                if connection is not None:
                    connection.execute("INSERT INTO module_results VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                       (case_id, identifier, position, *validated))
        except (KeyError, TypeError, RecursionError, OverflowError) as error:
            raise ValueError("invalid module archive graph") from error
