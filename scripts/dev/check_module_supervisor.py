#!/usr/bin/env python3
"""Physical M3.4 recipe. All data and state are temporary synthetic fixtures."""
import json
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from vigil import module_inputs, module_sandbox, module_store, module_supervisor, storage
from vigil.core import Manifest
from vigil.module_catalogue import Approval, Catalogue, manifest_digest
from vigil.module_transport_fixture import TransportFixture


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    label = {"fr": "Taille", "en": "Size"}
    manifest = Manifest.model_validate({
        "schema_version": 2, "api_version": 2, "id": "test.transport",
        "version": "1.0.0", "name": "Transport fixture", "category": "analysis",
        "capabilities": ["evidence.read", "results.write"],
        "contract": {"scopes": ["evidence"], "progress": "items", "results": {
            "example": {"version": 1, "label": label, "columns": ["value"],
                        "fields": {"value": {"type": "integer", "minimum": 0, "label": label}}}
        }},
    })
    catalogue = Catalogue([Approval(manifest.id, manifest.version, manifest_digest(manifest),
                                    "transport_fixture", frozenset(manifest.capabilities))])
    with tempfile.TemporaryDirectory(prefix="vigil-supervisor-") as directory:
        root = Path(directory)
        state = root / "cases.sqlite"
        with storage.database(state) as connection:
            case = storage.create_case(connection, "Synthetic isolation fixture", "Analyst")
        targets = {}
        for number, data in enumerate((b"first fixture", b"second fixture")):
            path = root / f"fixture-{number}.txt"
            path.write_bytes(data)
            record = storage.register_file(state, case, path, "Analyst")
            token = module_inputs.identity(["copy-v1", case, record["id"], record["sha256"], record["size"]])
            targets[token] = record["id"]
        budget = module_inputs.ReadBudget(1024, time.monotonic() + 60)
        adapter = TransportFixture(budget=budget)

        def resolve(reference):
            return module_inputs.open_copy_input(state, case, targets[reference], max_bytes=1024, budget=budget)

        launched = []
        original_exchange = module_sandbox.bounded_exchange
        original_transport = module_sandbox.run_transport_fixture
        attempts = 0

        def exchange(proc, data):
            launched.append(proc)
            return original_exchange(proc, data)

        def transport(data):
            nonlocal attempts
            attempts += 1
            if attempts == 2:
                return module_sandbox.run_termination_fixture(data)
            return original_transport(data)

        with patch.object(module_sandbox, "bounded_exchange", side_effect=exchange), \
             patch.object(module_sandbox, "run_transport_fixture", side_effect=transport):
            result = module_supervisor.execute(
                state, case, "Analyst", manifest, {"kind": "evidence", "references": list(targets)},
                {}, {"method": "synthetic"}, catalogue=catalogue, resolve=resolve, dispatch=adapter)
        require(len(launched) == 2, "expected two launched workers")
        require(all(p.poll() is not None for p in launched), "launcher not reaped")
        require(result["state"] == "failed", "terminated worker must fail")
        require("VIGIL_FIXTURE_WORKER_STARTED" in result["diagnostic"], "worker did not reach fault injection")
        persisted = module_store.list_results(state, case, result["id"])
        require(len(persisted["results"]) == 1, "expected only first committed result")
        require(persisted["results"][0]["target"] == next(iter(targets)), "wrong preserved target")
        require(persisted["results"][0]["payload"] == {"value": 13}, "wrong preserved measurement")
        with storage.database(state) as connection:
            require(connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "integrity failure")
            require(not connection.execute("PRAGMA foreign_key_check").fetchall(), "foreign key failure")
            count = connection.execute(
                "SELECT COUNT(*) FROM audit WHERE case_id=? AND action='module.input.verified'", (case,)
            ).fetchone()[0]
            require(count == 1, "unexpected verified input audit count")
        print(json.dumps({"worker_launches": len(launched), "launchers_reaped": True,
                          "run_state": result["state"], "committed_findings": 1,
                          "verified_inputs": count, "database_integrity": True,
                          "read_budget_remaining": budget.remaining,
                          "diagnostic": result["diagnostic"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
