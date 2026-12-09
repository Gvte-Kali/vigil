"""Core writer for validated module runs and bounded result batches."""

import json
from itertools import islice
from uuid import uuid4

from . import storage
from .core import Manifest
from .module_contract import Finding, InputScope, Provenance, validate_fields


BATCH_LIMIT = 128
TERMINAL = {"completed", "partial", "failed", "cancelled", "interrupted", "blocked"}


def validate_run(manifest, scope, parameters, provenance):
    if manifest.api_version != 2 or scope.kind not in manifest.contract.scopes:
        raise ValueError("module does not support this scope")
    encoded = validate_fields(manifest.contract.parameters, parameters)
    Provenance.model_validate(provenance)
    return encoded


def start_run(state, case_id, operator, manifest, scope, parameters, provenance):
    """Persist the exact contract before Core invokes an approved engine."""
    manifest = Manifest.model_validate(manifest)
    scope = InputScope.model_validate(scope)
    provenance = Provenance.model_validate(provenance)
    encoded = validate_run(manifest, scope, parameters, provenance)
    frozen = manifest.model_dump_json(exclude_none=True)
    if len(frozen.encode()) > 65_536:
        raise ValueError("frozen module manifest exceeds 64 KiB")
    identifier = uuid4().hex
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        connection.execute(
            """INSERT INTO module_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 'running')""",
            (case_id, identifier, manifest.id, manifest.version, frozen, scope.model_dump_json(),
             encoded, provenance.model_dump_json(), storage.utc_now()),
        )
        storage.audit(connection, operator, case_id, "module.run.start", {"run_id": identifier})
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


def append_results(state, case_id, run_id, findings):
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
        scope = InputScope.model_validate_json(run["scope"])
        position = connection.execute(
            "SELECT COALESCE(max(position),0) FROM module_results WHERE case_id = ? AND run_id = ?",
            (case_id, run_id),
        ).fetchone()[0]
        rows = result_rows(manifest, scope, batch)
        connection.executemany("INSERT INTO module_results VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (
            (case_id, run_id, number, *row) for number, row in enumerate(rows, position + 1)
        ))
    return len(batch)


def finish_run(state, case_id, run_id, operator, status):
    if status not in TERMINAL:
        raise ValueError("invalid terminal module state")
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        result = connection.execute(
            """UPDATE module_runs SET state = ?, ended_at = ?
               WHERE case_id = ? AND id = ? AND state = 'running'""",
            (status, storage.utc_now(), case_id, run_id),
        )
        if result.rowcount != 1:
            raise ValueError("module run is not writable")
        storage.audit(connection, operator, case_id, "module.run.finish", {"run_id": run_id, "state": status})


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
        return {"run": details, "results": results}
