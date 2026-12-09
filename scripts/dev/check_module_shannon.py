#!/usr/bin/env python3
"""Physical Shannon acceptance and comparative timings; temporary fixtures only."""
import hashlib
import json
import math
import os
import random
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from vigil import module_shannon_pilot, module_sandbox, module_store, storage, workflows


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    if os.geteuid() == 0:
        raise SystemExit("Run without sudo")
    rng = random.Random(20261209)
    fixtures = {
        "empty": b"",
        "constant": b"A"*4096,
        "uniform": bytes(range(256))*4096,
        "mixed": b"\0"*4096+bytes(range(256))*8193,
        "random": rng.randbytes(1024*1024+17),
        "large": bytes(range(256))*(65*4096),
    }
    with tempfile.TemporaryDirectory(prefix="vigil-shannon-") as directory:
        root = Path(directory)
        state = root/"cases.sqlite"
        with storage.database(state) as connection:
            case = storage.create_case(connection, "Synthetic Shannon fixture", "Analyst")
        records = []
        for name, data in fixtures.items():
            path = root/name
            path.write_bytes(data)
            record = storage.register_file(state, case, path, "Analyst")
            require(record["sha256"] == hashlib.sha256(data).hexdigest(), "fixture hash differs")
            records.append((name, record))
        with storage.database(state) as connection:
            custody = storage.case_storage_directory(state, case, connection=connection)
            relatives = {row["evidence_id"]: row["relative_path"] for row in connection.execute(
                "SELECT evidence_id,relative_path FROM evidence_copies WHERE case_id=?", (case,))}
        launched = []
        original_exchange = module_sandbox.bounded_stream_exchange

        def exchange(proc, read, total, deadline):
            launched.append(proc)
            return original_exchange(proc, read, total, deadline)

        timings = []
        compared = 0
        for sample in (0, 1024*1024):
            start = time.monotonic()
            legacy = {}
            for name, record in records:
                legacy[record["id"]] = workflows.measure_copy(
                    custody, relatives[record["id"]], record["size"], record["sha256"], sample)
            legacy_seconds = time.monotonic()-start
            start = time.monotonic()
            with patch.object(module_sandbox, "bounded_stream_exchange", side_effect=exchange):
                run = module_shannon_pilot.run_copies(state, case, "Analyst",
                    [r["id"] for _,r in records], sample_bytes=sample)
            pilot_seconds = time.monotonic()-start
            require(run["state"] == "completed", str(run))
            page = module_store.list_results(state, case, run["id"])["results"]
            require(len(page) == len(records), "wrong result count")
            for row in page:
                evidence = row["input_context"]["evidence_id"]
                expected = legacy.pop(evidence)
                fields = row["payload"]
                require(fields["state"] == expected[0], "state differs")
                require(fields["sample_bytes"] == expected[1], "sample size differs")
                require(row["examined"] == row["total"] == expected[1], "coverage differs")
                require(fields["file_bytes"] == next(r["size"] for _,r in records if r["id"] == evidence),
                        "file size differs")
                require((expected[2] is None and "entropy" not in fields) or
                        (expected[2] is not None and math.isclose(fields["entropy"], expected[2],
                                                                 abs_tol=1e-12, rel_tol=0)),
                        "entropy differs")
                compared += 1
            require(not legacy, "missing result")
            timings.append({"sample_bytes": sample, "legacy_seconds": round(legacy_seconds, 4),
                            "pilot_seconds": round(pilot_seconds, 4),
                            "pilot_over_legacy": round(pilot_seconds/max(legacy_seconds, 1e-9), 3)})
        require(len(launched) == 10, "unexpected worker count")
        require(all(p.poll() is not None for p in launched), "launcher not reaped")
        with storage.database(state) as connection:
            verified = connection.execute(
                "SELECT COUNT(*) FROM audit WHERE case_id=? AND action='module.input.verified'", (case,)
            ).fetchone()[0]
            require(verified == compared, "verified input count differs")
            require(connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "integrity failure")
            require(not connection.execute("PRAGMA foreign_key_check").fetchall(), "foreign key failure")
        print(json.dumps({"comparisons": compared, "worker_launches": len(launched),
                          "launchers_reaped": True, "verified_inputs": verified,
                          "database_integrity": True, "large_file_bytes": len(fixtures["large"]),
                          "timings": timings}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
