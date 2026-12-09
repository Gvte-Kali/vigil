"""Core writer for validated module runs and bounded result batches."""

import json
import re
from itertools import islice
from uuid import uuid4

from . import storage, module_run_inputs
from .core import Manifest
from .module_contract import Finding, InputScope, RegistryScope, Provenance, validate_fields


BATCH_LIMIT = 128
TERMINAL = {"completed", "partial", "failed", "cancelled", "interrupted", "blocked"}


def validate_run(manifest, scope, parameters, provenance):
    if manifest.api_version != 2 or scope.kind not in manifest.contract.scopes:
        raise ValueError("module does not support this scope")
    encoded = validate_fields(manifest.contract.parameters, parameters)
    Provenance.model_validate(provenance)
    return encoded


def start_run(state, case_id, operator, manifest, scope, parameters, provenance, *, plan_step=None, input_context=None):
    """Persist the exact contract before Core invokes an approved engine."""
    manifest = Manifest.model_validate(manifest)
    scope = InputScope.model_validate(scope)
    provenance = Provenance.model_validate(provenance)
    encoded = validate_run(manifest, scope, parameters, provenance)
    frozen = manifest.model_dump_json(exclude_none=True)
    if len(frozen.encode()) > 65_536:
        raise ValueError("frozen module manifest exceeds 64 KiB")
    if input_context is not None:
        if not isinstance(input_context, dict) or set(input_context) != set(scope.references):
            raise ValueError("input context differs from scope")
        if any(not isinstance(value, dict) for value in input_context.values()):
            raise ValueError("invalid input context")
        if len(json.dumps(input_context, ensure_ascii=True, allow_nan=False).encode()) > 65536:
            raise ValueError("input context exceeds 64 KiB")
    identifier = uuid4().hex
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        connection.execute(
            """INSERT INTO module_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 'running')""",
            (case_id, identifier, manifest.id, manifest.version, frozen, scope.model_dump_json(),
             encoded, provenance.model_dump_json(), storage.utc_now()),
        )
        if plan_step is not None:
            from .module_plans import link_step

            plan_id, position = plan_step
            link_step(connection, case_id, plan_id, position, identifier)
        storage.audit(connection, operator, case_id, "module.run.start", {"run_id": identifier})
        if input_context is not None:
            storage.audit(connection, operator, case_id, "module.run.inputs", {
                "run_id": identifier, "inputs": input_context,
            })
    return identifier


def result_rows(manifest, scope, items):
    for item in items:
        finding = Finding.model_validate(item)
        if finding.target not in scope.references:
            raise ValueError("result target is outside the authorized scope")
        payload = finding.validate_for(manifest.contract)
        yield (
            finding.schema_id, manifest.contract.results[finding.schema_id].version,
            finding.kind, finding.target, finding.coverage.examined, finding.coverage.total, payload,
            finding.diagnostic.model_dump_json() if finding.diagnostic is not None else None,
        )


def append_results(state, case_id, run_id, findings, *, verified_input=None, operator=None):
    batch = list(islice(findings, BATCH_LIMIT + 1))
    if not 1 <= len(batch) <= BATCH_LIMIT:
        raise ValueError("invalid result batch size")
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        run = connection.execute(
            "SELECT manifest, scope FROM module_runs WHERE case_id = ? AND id = ? AND state = 'running'",
            (case_id, run_id),
        ).fetchone()
        if run is None:
            raise ValueError("module run is not writable")
        manifest = Manifest.model_validate_json(run["manifest"])
        raw_scope = json.loads(run["scope"])
        normalized = raw_scope.get("representation") == "registry_v1"
        scope = RegistryScope.model_validate(raw_scope) if normalized else InputScope.model_validate(raw_scope)
        if normalized:
            targets = list(dict.fromkeys(Finding.model_validate(item).target for item in batch))
            if any(not module_run_inputs.contains(connection, case_id, run_id, target) for target in targets):
                raise ValueError("result target is outside the authorized scope")
            scope = InputScope(kind=scope.kind, references=targets)
        position = connection.execute(
            "SELECT COALESCE(max(position),0) FROM module_results WHERE case_id = ? AND run_id = ?",
            (case_id, run_id),
        ).fetchone()[0]
        if verified_input is not None:
            if (not isinstance(verified_input, dict) or set(verified_input) != {"reference", "identity", "size"}
                    or not isinstance(verified_input["identity"], str)
                    or not re.fullmatch(r"[0-9a-f]{64}", verified_input["identity"])
                    or verified_input["reference"] not in scope.references
                    or type(verified_input["size"]) is not int or not 0 <= verified_input["size"] < 2**63
                    or not operator):
                raise ValueError("invalid verified input record")
            if any(Finding.model_validate(item).target != verified_input["reference"] for item in batch):
                raise ValueError("verified input differs from findings")
        rows = result_rows(manifest, scope, batch)
        connection.executemany("INSERT INTO module_results VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (
            (case_id, run_id, number, *row) for number, row in enumerate(rows, position + 1)
        ))
        if verified_input is not None:
            storage.audit(connection, operator, case_id, "module.input.verified", {
                "run_id": run_id, **verified_input, "first_position": position + 1,
                "last_position": position + len(batch),
            })
    return len(batch)


def finish_run(state, case_id, run_id, operator, status, *, diagnostic=None):
    if status not in TERMINAL:
        raise ValueError("invalid terminal module state")
    if diagnostic is not None and (not isinstance(diagnostic, str) or len(diagnostic) > 2000):
        raise ValueError("invalid run diagnostic")
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        if status == "completed":
            run = connection.execute("SELECT scope FROM module_runs WHERE case_id=? AND id=? AND state='running'",
                                     (case_id, run_id)).fetchone()
            if run is not None and json.loads(run[0]).get("representation") == "registry_v1":
                scope = RegistryScope.model_validate_json(run[0])
                if module_run_inputs.descriptor(connection, case_id, run_id) != {
                        "count": scope.count, "sha256": scope.sha256}:
                    raise ValueError("normalized registry differs from frozen scope")
                covered = connection.execute(
                    """SELECT COUNT(DISTINCT r.target) FROM module_results r
                       JOIN module_run_inputs i ON i.case_id=r.case_id AND i.run_id=r.run_id
                            AND i.reference=r.target
                       WHERE r.case_id=? AND r.run_id=?""", (case_id, run_id)).fetchone()[0]
                incomplete = connection.execute(
                    """SELECT 1 FROM module_results WHERE case_id=? AND run_id=?
                       AND (kind IN ('error','unavailable','partial') OR total IS NULL OR examined<>total)
                       LIMIT 1""", (case_id, run_id)).fetchone()
                if covered != scope.count or incomplete:
                    raise ValueError("normalized run has incomplete coverage")
        result = connection.execute(
            """UPDATE module_runs SET state = ?, ended_at = ?
               WHERE case_id = ? AND id = ? AND state = 'running'""",
            (status, storage.utc_now(), case_id, run_id),
        )
        if result.rowcount != 1:
            raise ValueError("module run is not writable")
        detail = {"run_id": run_id, "state": status}
        if diagnostic is not None:
            detail["diagnostic"] = diagnostic
        storage.audit(connection, operator, case_id, "module.run.finish", detail)


def list_results(state, case_id, run_id, *, after=0, limit=100):
    if not 1 <= limit <= BATCH_LIMIT or not 0 <= after < 2**63:
        raise ValueError("invalid result page")
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        run = connection.execute(
            "SELECT * FROM module_runs WHERE case_id = ? AND id = ?", (case_id, run_id),
        ).fetchone()
        if run is None:
            raise ValueError("unknown module run in this case")
        results = [dict(row) for row in connection.execute(
            """SELECT * FROM module_results WHERE case_id = ? AND run_id = ? AND position > ?
               ORDER BY position LIMIT ?""", (case_id, run_id, after, limit),
        )]
        details = dict(run)
        for key in ("manifest", "scope", "parameters", "provenance"):
            details[key] = json.loads(details[key])
        for row in results:
            row["payload"] = json.loads(row["payload"])
            if row["diagnostic"] is not None:
                row["diagnostic"] = json.loads(row["diagnostic"])
        by_position = {row["position"]: row for row in results}
        for row in results:
            row["qualifications"] = []
        if results:
            for event in connection.execute(
                """SELECT audit.details, audit.timestamp, operators.name, archive_events.provenance
                   FROM audit JOIN operators ON operators.id = audit.operator_id
                   LEFT JOIN archive_events USING (sequence)
                   WHERE audit.case_id = ? AND audit.action = 'module.result.qualify'
                   ORDER BY audit.sequence""", (case_id,),
            ):
                try:
                    detail = json.loads(event["details"])
                    if (not isinstance(detail, dict) or detail.get("run_id") != run_id
                            or type(detail.get("position")) is not int
                            or detail["position"] not in by_position
                            or not isinstance(detail.get("assessment"), str)):
                        continue
                    provenance = json.loads(event["provenance"]) if event["provenance"] else {}
                except (ValueError, RecursionError):
                    continue
                by_position[detail["position"]]["qualifications"].append({
                    "operator": provenance.get("operator", event["name"]),
                    "timestamp": event["timestamp"], "assessment": detail["assessment"],
                })
        # Presentation only: archived descriptions are never live read grants.
        contexts = []
        if details["scope"].get("representation") == "registry_v1":
            for row in results:
                entry = connection.execute(
                    "SELECT context FROM module_run_inputs WHERE case_id=? AND run_id=? AND reference=?",
                    (case_id, run_id, row["target"])).fetchone()
                row["input_context"] = json.loads(entry[0]) if entry else None
                # Registry descriptions are descriptive only, even when local.
                row["input_context_historical"] = None
            return {"run": details, "results": results}
        for event in connection.execute(
            """SELECT audit.details, archive_events.provenance FROM audit
               LEFT JOIN archive_events USING(sequence)
               WHERE audit.case_id=? AND audit.action='module.run.inputs'
               ORDER BY audit.sequence""", (case_id,),
        ):
            try:
                detail = json.loads(event["details"])
                if not isinstance(detail, dict) or detail.get("run_id") != run_id:
                    continue
                inputs = detail.get("inputs")
                if (not isinstance(inputs, dict)
                        or set(inputs) != set(details["scope"]["references"])
                        or any(not isinstance(value, dict) for value in inputs.values())
                        or len(json.dumps(inputs, ensure_ascii=True, allow_nan=False).encode()) > 65536):
                    continue
                contexts.append((inputs, event["provenance"] is not None))
                if len(contexts) > 1:
                    break
            except (ValueError, TypeError, RecursionError):
                continue
        inputs, historical = contexts[0] if len(contexts) == 1 else ({}, None)
        for row in results:
            row["input_context"] = inputs.get(row["target"])
            row["input_context_historical"] = historical if row["input_context"] is not None else None
        return {"run": details, "results": results}


def qualify_result(state, case_id, run_id, position, operator, assessment):
    """Attach an append-only, case-scoped human assessment to a terminal result."""
    if type(position) is not int or not 1 <= position < 2**63:
        raise ValueError("invalid result position")
    if not assessment.strip() or len(assessment) > 4000 or "\0" in assessment:
        raise ValueError("assessment must contain 1 to 4,000 characters")
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        if connection.execute(
            """SELECT 1 FROM module_results f JOIN module_runs r
               ON r.case_id = f.case_id AND r.id = f.run_id
               WHERE f.case_id = ? AND f.run_id = ? AND f.position = ? AND r.state <> 'running'""",
            (case_id, run_id, position),
        ).fetchone() is None:
            raise ValueError("unknown or unfinished module result in this case")
        storage.audit(connection, operator, case_id, "module.result.qualify", {
            "run_id": run_id, "position": position, "assessment": assessment,
        })


def start_registry_run(state, case_id, operator, manifest, kind, parameters, provenance, entries):
    """Freeze a standalone run and its exact input registry in one transaction."""
    manifest = Manifest.model_validate(manifest)
    provenance = Provenance.model_validate(provenance)
    placeholder = RegistryScope(kind=kind, count=1, sha256="0"*64)
    encoded = validate_run(manifest, placeholder, parameters, provenance)
    frozen = manifest.model_dump_json(exclude_none=True)
    if len(frozen.encode()) > 65536:
        raise ValueError("frozen module manifest exceeds 64 KiB")
    identifier = uuid4().hex
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        connection.execute(
            """INSERT INTO module_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 'running')""",
            (case_id, identifier, manifest.id, manifest.version, frozen,
             placeholder.model_dump_json(), encoded, provenance.model_dump_json(), storage.utc_now()))
        # Trusted Core selection factories use the same transaction as the freeze.
        selected = entries(connection) if callable(entries) else entries
        module_run_inputs.freeze(connection, case_id, identifier, selected)
        scope = RegistryScope(kind=kind, **module_run_inputs.descriptor(connection, case_id, identifier))
        connection.execute("UPDATE module_runs SET scope=? WHERE case_id=? AND id=?",
                           (scope.model_dump_json(), case_id, identifier))
        storage.audit(connection, operator, case_id, "module.run.start", {"run_id": identifier})
    return identifier
