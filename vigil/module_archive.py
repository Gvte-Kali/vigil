"""Portable terminal module runs. Archive references are historical only."""

import json
import re
from datetime import datetime

from .core import Manifest
from .module_contract import InputScope, RegistryScope
from . import module_run_inputs
from .module_store import TERMINAL, result_rows, validate_run


def export_graph(connection, case_id, *, limit):
    graph = []
    remaining = limit
    for run in connection.execute(
        """SELECT id, module_id, module_version, manifest, scope, parameters, provenance,
                  started_at, ended_at, state FROM module_runs WHERE case_id = ? ORDER BY id""", (case_id,),
    ):
        if run["state"] not in TERMINAL:
            raise ValueError("case has an unfinished module run")
        item = {**dict(run), "results": []}
        raw_scope = json.loads(run["scope"])
        if raw_scope.get("representation") == "registry_v1":
            scope = RegistryScope.model_validate(raw_scope)
            if module_run_inputs.descriptor(connection, case_id, run["id"]) != {
                "count": scope.count, "sha256": scope.sha256
            }:
                raise ValueError("normalized registry differs from frozen scope")
            item["inputs"] = []
            after = 0
            while True:
                page = module_run_inputs.page(connection, case_id, run["id"], after=after)
                if not page:
                    break
                for entry in page:
                    remaining -= len(json.dumps(entry, ensure_ascii=True)) + 1
                    if remaining < 0:
                        raise ValueError("module graph exceeds archive manifest size limit")
                    item["inputs"].append(entry)
                after = page[-1]["position"]
        elif connection.execute(
            "SELECT 1 FROM module_run_inputs WHERE case_id=? AND run_id=? LIMIT 1",
            (case_id, run["id"])
        ).fetchone():
            raise ValueError("normalized input registry requires a newer archive format and matching scope")
        remaining -= len(json.dumps({key: value for key, value in item.items() if key != "inputs"},
                                    ensure_ascii=True)) + 1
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


def restore_graph(graph, connection=None, case_id=None, *, allow_registry=False):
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
            raw_scope = json.loads(run["scope"])
            normalized = isinstance(raw_scope, dict) and raw_scope.get("representation") == "registry_v1"
            if normalized:
                if not allow_registry:
                    raise ValueError("normalized registry requires archive schema 9")
                scope = RegistryScope.model_validate(raw_scope)
                inputs = run.get("inputs")
                targets = validate_registry(inputs, scope)
            else:
                if "inputs" in run:
                    raise ValueError("unexpected normalized input registry")
                scope = InputScope.model_validate(raw_scope)
                targets = set(scope.references)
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
            if normalized and connection is not None:
                connection.executemany("INSERT INTO module_run_inputs VALUES (?,?,?,?,?)", (
                    (case_id, identifier, entry["position"], entry["reference"],
                     json.dumps(entry["context"], ensure_ascii=True, allow_nan=False,
                                sort_keys=True, separators=(",", ":"))) for entry in inputs))
            for position, row in enumerate(run["results"], 1):
                finding = {
                    "schema_id": row["schema_id"], "kind": row["kind"], "target": row["target"],
                    "coverage": {"examined": row["examined"], "total": row["total"]},
                    "fields": json.loads(row["payload"]),
                    "diagnostic": None if row["diagnostic"] is None else json.loads(row["diagnostic"]),
                }
                if finding["target"] not in targets:
                    raise ValueError("result target is outside the authorized scope")
                target_scope = InputScope(kind=scope.kind, references=[finding["target"]])
                (validated,) = result_rows(manifest, target_scope, (finding,))
                if type(row["schema_version"]) is not int or row["schema_version"] != validated[1]:
                    raise ValueError("result schema version differs from manifest")
                if connection is not None:
                    connection.execute("INSERT INTO module_results VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                       (case_id, identifier, position, *validated))
        except (KeyError, TypeError, RecursionError, OverflowError) as error:
            raise ValueError("invalid module archive graph") from error


def validate_registry(inputs, scope):
    """Validate an untrusted portable registry without opening any source."""
    import hashlib
    if not isinstance(inputs, list) or len(inputs) != scope.count:
        raise ValueError("normalized registry count differs from scope")
    digest = hashlib.sha256()
    targets = set()
    remaining = module_run_inputs.MAX_CONTEXT_BYTES
    for position, entry in enumerate(inputs, 1):
        if (not isinstance(entry, dict) or set(entry) != {"position", "reference", "context"}
                or type(entry["position"]) is not int or entry["position"] != position
                or not isinstance(entry["reference"], str) or not 1 <= len(entry["reference"]) <= 256
                or "\0" in entry["reference"] or entry["reference"] in targets
                or not isinstance(entry["context"], dict)):
            raise ValueError("invalid normalized registry entry")
        targets.add(entry["reference"])
        reference = entry["reference"].encode()
        context = json.dumps(entry["context"], ensure_ascii=True, allow_nan=False,
                             sort_keys=True, separators=(",", ":")).encode()
        remaining -= len(reference) + len(context)
        if remaining < 0 or len(context) > 65536:
            raise ValueError("normalized registry metadata budget exceeded")
        for part in (reference, context):
            digest.update(len(part).to_bytes(8, "big"))
            digest.update(part)
    if digest.hexdigest() != scope.sha256:
        raise ValueError("normalized registry fingerprint differs from scope")
    return targets
