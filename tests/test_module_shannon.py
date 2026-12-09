import collections
import json
import math
import os
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from vigil import module_shannon, module_sandbox, module_inputs
from vigil.module_contract import Finding


class ShannonPilotTest(unittest.TestCase):
    def test_histogram_rejects_malformed_worker_response(self):
        for counts in ([True]*256, [0]*256, [1], [-1]+[0]*255, {}):
            with patch.object(module_sandbox, "_run_fixed", return_value=json.dumps(counts).encode()):
                with self.assertRaisesRegex(ValueError, "invalid isolated histogram"):
                    module_shannon.histogram(b"x")

    def test_entropy_and_empty_and_explicit_sample(self):
        def counts(read, total, deadline):
            counter = collections.Counter()
            offset = 0
            while offset < total:
                block = read(min(127, total-offset), offset)
                counter.update(block)
                offset += len(block)
            return [counter[i] for i in range(256)]
        with tempfile.TemporaryFile() as stream:
            budget = module_inputs.ReadBudget(100000, time.monotonic()+60)
            pilot = module_shannon.ShannonPilot(budget)
            with patch.object(module_shannon, "stream_histogram", side_effect=counts):
                for data, sample, expected, examined in (
                    (b"", 0, None, 0), (b"x"*512, 0, 0, 512),
                    (bytes(range(256))*2, 0, 8, 512),
                    (bytes(range(256))*2, 256, 8, 256),
                    (b"ab"*100, 0, 1, 200),
                ):
                    stream.seek(0)
                    stream.truncate()
                    stream.write(data)
                    stream.flush()
                    item = SimpleNamespace(size=len(data), descriptor=stream.fileno(), reference="fixture")
                    finding, = pilot("shannon_pilot", item, {"sample_bytes": sample})
                    Finding.model_validate(finding).validate_for(module_shannon.MANIFEST.contract)
                    self.assertEqual(finding["fields"].get("entropy"), expected)
                    self.assertEqual(finding["coverage"], {"examined": examined, "total": examined})
                    self.assertEqual(finding["fields"]["file_bytes"], len(data))
                    self.assertEqual(finding["fields"]["state"], "empty" if not data else "measured")
                with patch.object(module_shannon, "CHUNK", 127):
                    stream.seek(0)
                    stream.truncate()
                    stream.write(bytes(range(256))*2)
                    stream.flush()
                    item = SimpleNamespace(size=512, descriptor=stream.fileno(), reference="fixture")
                    finding, = pilot("shannon_pilot", item, {"sample_bytes": 0})
                    self.assertAlmostEqual(finding["fields"]["entropy"], 8)
            with self.assertRaisesRegex(ValueError, "remaining read budget"):
                pilot("shannon_pilot", SimpleNamespace(size=module_shannon.MAX_SAMPLE+1),
                      {"sample_bytes": 0})

    def test_real_fixed_worker_math_without_namespace(self):
        # Exercise the fixed worker program only; physical confinement has
        # its own separate acceptance recipe.
        import subprocess
        import sys
        data = bytes(range(256))*3
        result = subprocess.run([sys.executable, "-I", "-B", "-c", module_shannon.HISTOGRAM],
                                input=data, capture_output=True, timeout=5, check=True)
        self.assertEqual(json.loads(result.stdout), [3]*256)


    def test_entropy_unit_respects_scalar_contract(self):
        field = module_shannon.MANIFEST.contract.results["entropy"].fields["entropy"]
        self.assertEqual(field.unit, "bit/B")
        self.assertEqual(field.label.fr, "Entropie de Shannon")
        self.assertEqual(field.label.en, "Shannon entropy")


    def test_stream_full_read_beyond_64_mib_is_not_truncated(self):
        total = 65 * 1024**2
        budget = module_inputs.ReadBudget(total, time.monotonic()+60)
        pilot = module_shannon.ShannonPilot(budget)
        def synthetic_worker(read, count, deadline):
            self.assertEqual(count, total)
            return [count] + [0]*255
        with patch.object(module_shannon, "stream_histogram", side_effect=synthetic_worker) as launch:
            result, = pilot("shannon_pilot", SimpleNamespace(size=total, descriptor=-1, reference="large"),
                            {"sample_bytes": 0})
            self.assertEqual(launch.call_count, 1)
        self.assertEqual(result["coverage"], {"examined": total, "total": total})
        self.assertEqual(result["fields"]["entropy"], 0)

    def test_real_stream_worker_and_transport(self):
        import subprocess
        import sys
        data = bytes(range(256))*8193
        requests = []
        def read(count, offset):
            requests.append(count)
            return data[offset:offset+count]
        with subprocess.Popen([sys.executable, "-I", "-B", "-c",
                               module_shannon.STREAM_HISTOGRAM, str(len(data))],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as proc:
            try:
                output = module_sandbox.bounded_stream_exchange(proc, read, len(data), time.monotonic()+15)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        self.assertEqual(json.loads(output), [8193]*256)
        self.assertGreater(len(requests), 1)
        self.assertLessEqual(max(requests), module_sandbox.MAX_INPUT)

    def test_stream_truncation_and_invalid_response(self):
        import subprocess
        import sys
        with subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.buffer.read()"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as proc:
            try:
                with self.assertRaisesRegex(ValueError, "truncated"):
                    module_sandbox.bounded_stream_exchange(proc, lambda count, offset: b"", 3,
                                                           time.monotonic()+5)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        with patch.object(module_sandbox, "_run_fixed_stream", return_value=b"[]"):
            with self.assertRaisesRegex(ValueError, "invalid isolated histogram"):
                module_shannon.stream_histogram(None, 3, time.monotonic()+5)


    def test_pilot_copies_persist_verified_results_and_reject_foreign_case(self):
        from contextlib import nullcontext
        from pathlib import Path
        from vigil import device_manager, module_shannon_pilot, module_store, storage

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            path = root / "uniform"
            path.write_bytes(bytes(range(256))*2)
            record = storage.register_file(state, case, path, "Analyst")
            def worker(read, total, deadline):
                counter = collections.Counter(read(total, 0))
                return [counter[i] for i in range(256)]
            with patch.object(device_manager, "device_lease", return_value=nullcontext()), \
                 patch("vigil.module_catalogue.shutil.which", return_value="/usr/bin/fixture"), \
                 patch.object(module_shannon, "stream_histogram", side_effect=worker):
                result = module_shannon_pilot.run_copies(state, case, "Analyst", [record["id"]],
                                                         sample_bytes=256, max_read=1280)
                self.assertEqual(result["state"], "completed", result)
                page = module_store.list_results(state, case, result["id"])
                self.assertEqual(page["results"][0]["payload"]["entropy"], 8)
                self.assertEqual(page["results"][0]["payload"]["file_bytes"], 512)
                self.assertEqual(page["results"][0]["examined"], 256)
                with storage.database(state) as connection:
                    events = connection.execute(
                        "SELECT details FROM audit WHERE case_id=? AND action='module.input.verified'", (case,)
                    ).fetchall()
                    self.assertEqual(len(events), 1)
                    detail = json.loads(events[0][0])
                    self.assertEqual(detail["reference"], page["results"][0]["target"])
                    self.assertNotEqual(detail["reference"], detail["identity"])
                failed = module_shannon_pilot.run_copies(state, case, "Analyst", ["f"*32],
                                                         sample_bytes=256)
                self.assertEqual(failed["state"], "failed")
                self.assertEqual(module_store.list_results(state, case, failed["id"])["results"], [])
                with self.assertRaisesRegex(ValueError, "duplicate"):
                    module_shannon_pilot.run_copies(state, case, "Analyst", [record["id"]]*2,
                                                    sample_bytes=256)
                limited = module_shannon_pilot.run_copies(state, case, "Analyst", [record["id"]],
                                                          sample_bytes=256, max_read=1279)
                self.assertEqual(limited["state"], "failed")
                self.assertEqual(module_store.list_results(state, case, limited["id"])["results"], [])

    def test_indexed_pilot_passes_exact_case_owned_keys(self):
        from contextlib import contextmanager, nullcontext
        from vigil import module_shannon_pilot

        @contextmanager
        def resolver(state, case, source, snapshot, partition, path):
            self.assertEqual((case, source, snapshot, partition, path),
                             ("a"*32, "b"*32, "c"*32, "d"*32, b"folder/file"))
            yield module_inputs.ResolvedInput("verified", 0, -1, "e"*64)

        def execute(state, case, operator, manifest, scope, parameters, provenance, **kwargs):
            self.assertEqual(scope["kind"], "files")
            with kwargs["resolve"](scope["references"][0]) as item:
                self.assertEqual(item.reference, scope["references"][0])
                self.assertEqual(item.identity, "e"*64)
            return {"state": "completed"}

        with patch.object(module_inputs, "open_indexed_input", side_effect=resolver), \
             patch.object(module_shannon_pilot.module_supervisor, "execute", side_effect=execute):
            self.assertEqual(module_shannon_pilot.run_indexed(None, "a"*32, "Analyst",
                             "b"*32, "c"*32, [("d"*32, b"folder/file")], sample_bytes=0)["state"],
                             "completed")
        with self.assertRaisesRegex(ValueError, "relative"):
            module_shannon_pilot.run_indexed(None, "a"*32, "Analyst", "b"*32, "c"*32,
                                             [("d"*32, b"../file")], sample_bytes=0)


    def test_inventory_selection_propagates_partial_and_refuses_truncation(self):
        from contextlib import nullcontext
        from vigil import device_manager, module_shannon_pilot

        selected = [{"partition_id": "d"*32, "relative_path": b"folder/file"}]
        with patch.object(device_manager, "device_lease", return_value=nullcontext()), \
             patch.object(module_shannon_pilot.storage, "database", return_value=nullcontext(None)), \
             patch.object(module_shannon_pilot.storage, "require_active_case"), \
             patch.object(module_shannon_pilot.workflows, "select_files",
                          return_value=(selected, "partial")) as select, \
             patch.object(module_shannon_pilot, "run_indexed", return_value={"state": "partial"}) as run:
            result = module_shannon_pilot.run_inventory(None, "a"*32, "Analyst", "b"*32, "c"*32,
                                                        sample_bytes=0, prefix=b"folder")
            self.assertEqual(result["state"], "partial")
            self.assertEqual(select.call_args.kwargs["prefix"], b"folder")
            self.assertTrue(run.call_args.kwargs["inventory_partial"])
            self.assertEqual(run.call_args.args[5], [("d"*32, b"folder/file")])
            select.return_value = (selected*257, "complete")
            with self.assertRaisesRegex(ValueError, "1 to 256"):
                module_shannon_pilot.run_inventory(None, "a"*32, "Analyst", "b"*32, "c"*32, sample_bytes=0)
            self.assertEqual(run.call_count, 1)
            select.return_value = ([], "complete")
            from unittest.mock import MagicMock
            connection = MagicMock()
            connection.execute.return_value = []
            with patch.object(module_shannon_pilot.storage, "database", return_value=nullcontext(connection)):
                with self.assertRaisesRegex(ValueError, "no live mount binding"):
                    module_shannon_pilot.run_inventory(None, "a"*32, "Analyst", "b"*32, "c"*32, sample_bytes=0)

    def test_input_context_and_partial_state_persisted(self):
        from contextlib import nullcontext
        from pathlib import Path
        from vigil import device_manager, module_shannon_pilot, module_store, storage

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            path = root / "uniform"
            path.write_bytes(b"abc")
            record = storage.register_file(state, case, path, "Analyst")
            def worker(read, total, deadline):
                counter = collections.Counter(read(total, 0))
                return [counter[i] for i in range(256)]
            with patch.object(device_manager, "device_lease", return_value=nullcontext()), \
                 patch("vigil.module_catalogue.shutil.which", return_value="/usr/bin/fixture"), \
                 patch.object(module_shannon, "stream_histogram", side_effect=worker):
                result = module_shannon_pilot.run_copies(state, case, "Analyst", [record["id"]], sample_bytes=0)
            self.assertEqual(result["state"], "completed", result)
            page = module_store.list_results(state, case, result["id"])
            reference = page["results"][0]["target"]
            with storage.database(state) as connection:
                row = connection.execute(
                    "SELECT details FROM audit WHERE case_id=? AND action='module.run.inputs'", (case,)
                ).fetchone()
            self.assertEqual(json.loads(row[0]), {"run_id": result["id"], "inputs": {
                reference: {"kind": "evidence", "evidence_id": record["id"]}}})
            with self.assertRaisesRegex(ValueError, "differs from scope"):
                module_store.start_run(state, case, "Analyst", module_shannon.MANIFEST,
                    {"kind": "evidence", "references": ["fixture"]}, {"sample_bytes": 0},
                    {"method": "test"}, input_context={})


    def test_empty_inventory_records_scope_without_measurement(self):
        from pathlib import Path
        from vigil import module_shannon_pilot, module_store, storage
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            with patch("vigil.module_catalogue.shutil.which", return_value="/usr/bin/fixture"):
                for coverage, expected in (("complete", "completed"), ("partial", "partial")):
                    result = module_shannon_pilot._empty_inventory(state, case, "Analyst",
                        "b"*32, "c"*32, None, None, coverage, 0, 1024)
                    self.assertEqual(result["state"], expected)
                    page = module_store.list_results(state, case, result["id"])
                    self.assertEqual(page["results"], [])
                    self.assertEqual(page["run"]["scope"]["kind"], "snapshot")

    def test_offline_input_description_survives_archive(self):
        from pathlib import Path
        from contextlib import nullcontext
        from vigil import module_shannon_pilot, module_store, storage, device_manager
        from vigil.case_export import export_case
        from vigil.case_import import import_archive
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            path = root / "fixture"
            path.write_bytes(b"abc")
            record = storage.register_file(state, case, path, "Analyst")
            def worker(read, total, deadline):
                counts = collections.Counter(read(total, 0))
                return [counts[i] for i in range(256)]
            with patch.object(device_manager, "device_lease", return_value=nullcontext()), \
                 patch("vigil.module_catalogue.shutil.which", return_value="/usr/bin/fixture"), \
                 patch.object(module_shannon, "stream_histogram", side_effect=worker):
                result = module_shannon_pilot.run_copies(state, case, "Analyst", [record["id"]], sample_bytes=0)
            self.assertEqual(result["state"], "completed", result)
            row = module_store.list_results(state, case, result["id"])["results"][0]
            self.assertEqual(row["input_context"], {"kind": "evidence", "evidence_id": record["id"]})
            self.assertFalse(row["input_context_historical"])
            archive = export_case(state, case, "Analyst", root)
            imported = import_archive(state, archive.archive, "Reviewer")["case_id"]
            row2 = module_store.list_results(state, imported, result["id"])["results"][0]
            self.assertEqual(row2["input_context"], row["input_context"])
            self.assertTrue(row2["input_context_historical"])


    def test_large_inventory_shared_budget_and_one_run(self):
        from pathlib import Path
        from contextlib import contextmanager, nullcontext
        from vigil import device_manager, module_shannon_pilot, module_store, storage
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            source, snapshot, partition = "b"*32, "c"*32, "d"*32
            rows = [{"partition_id": partition, "relative_path": f"folder/{i:04}".encode(), "size": 1}
                    for i in range(300)]
            path = root / "fixture"
            path.write_bytes(b"x")
            @contextmanager
            def resolve(state_arg, case_arg, source_arg, snapshot_arg, part, path_arg):
                self.assertEqual((state_arg, case_arg, source_arg, snapshot_arg, part),
                                 (state, case, source, snapshot, partition))
                self.assertTrue(path_arg.startswith(b"folder/"))
                with path.open("rb") as stream:
                    yield module_inputs.ResolvedInput("verified", 1, stream.fileno(), "a"*64)
            def worker(read, total, deadline):
                counts = collections.Counter(read(total, 0))
                return [counts[i] for i in range(256)]
            # Real writer, registry, supervisor and descriptor reads; simulated
            # inventory and mount binding, simulated worker transport.
            original_database = storage.database
            with original_database(state) as connection:
                # Supply snapshot status through a fixture without manufacturing
                # a live mount binding.
                connection.execute("CREATE TABLE fixture_snapshot(status TEXT)")
                connection.execute("INSERT INTO fixture_snapshot VALUES ('complete')")
            class ConnectionProxy:
                def __init__(self, connection):
                    self.connection = connection
                def execute(self, sql, args=()):
                    if sql.startswith("SELECT status FROM index_snapshots"):
                        return self.connection.execute("SELECT status FROM fixture_snapshot")
                    return self.connection.execute(sql, args)
                def __getattr__(self, name):
                    return getattr(self.connection, name)
            @contextmanager
            def database(*args, **kwargs):
                with original_database(*args, **kwargs) as connection:
                    yield ConnectionProxy(connection)
            def pages(connection, *args, **kwargs):
                self.assertEqual(args, (case, source, snapshot))
                self.assertEqual(kwargs["prefix"], b"folder")
                yield from (rows[i:i+128] for i in range(0, len(rows), 128))
            with patch.object(device_manager, "device_lease", return_value=nullcontext()), \
                 patch.object(storage, "database", side_effect=database), \
                 patch.object(module_shannon_pilot.module_inventory, "pages", side_effect=pages), \
                 patch.object(module_inputs, "open_indexed_input", side_effect=resolve), \
                 patch("vigil.module_catalogue.shutil.which", return_value="/usr/bin/fixture"), \
                 patch.object(module_shannon, "stream_histogram", side_effect=worker):
                complete = module_shannon_pilot.run_large_inventory(state, case, "Analyst", source, snapshot,
                    sample_bytes=0, prefix=b"folder", max_read=300)
                limited = module_shannon_pilot.run_large_inventory(state, case, "Analyst", source, snapshot,
                    sample_bytes=0, prefix=b"folder", max_read=129)
            self.assertEqual(complete["state"], "completed", complete)
            self.assertEqual(limited["state"], "failed", limited)
            with original_database(state) as connection:
                for run, count in ((complete,300), (limited,129)):
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_results WHERE case_id=? AND run_id=?",
                                                        (case,run["id"])).fetchone()[0],count)
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_run_inputs WHERE case_id=? AND run_id=?",
                                                        (case,run["id"])).fetchone()[0],300)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_runs").fetchone()[0],2)
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(),[])
            page = module_store.list_results(state, case, complete["id"], after=299)
            self.assertEqual(page["results"][0]["payload"]["entropy"],0)
            self.assertEqual(page["run"]["scope"]["count"],300)


    def test_legacy_copy_parity_with_real_stream_worker(self):
        """Compare actual legacy copy reads against the new fixed program.

        Only the namespace launcher is replaced; the subprocess transport,
        histogram validation, read budget and entropy calculation are real.
        """
        import hashlib
        import random
        import subprocess
        import sys
        from pathlib import Path
        from vigil import workflows

        launches = []
        def launch(read, total, code, *, deadline):
            self.assertEqual(code, module_shannon.STREAM_HISTOGRAM)
            launches.append(total)
            with subprocess.Popen([sys.executable, "-I", "-B", "-c", code, str(total)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE) as proc:
                try:
                    return module_sandbox.bounded_stream_exchange(proc, read, total, deadline)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()

        rng = random.Random(20261209)
        fixtures = {
            "empty": b"",
            "constant": b"Z"*1024,
            "uniform": bytes(range(256))*8,
            "skewed": b"A"*997+b"BCD",
            "mixed": b"\0"*4096+bytes(range(256))*8193,
            "random": rng.randbytes(65537),
        }
        with tempfile.TemporaryDirectory() as tmp:
            custody = Path(tmp)
            (custody/"preuves"/"fixture").mkdir(parents=True)
            for name, data in fixtures.items():
                relative = "preuves/fixture/"+name
                path = custody/relative
                path.write_bytes(data)
                path.chmod(0o400)
                digest = hashlib.sha256(data).hexdigest()
                for sample in (0, 1, 257, 1024*1024):
                    with self.subTest(name=name, sample=sample):
                        legacy = workflows.measure_copy(custody, relative, len(data), digest, sample)
                        budget = module_inputs.ReadBudget(len(data), time.monotonic()+15)
                        with path.open("rb") as stream, patch.object(module_sandbox, "_run_fixed_stream", side_effect=launch):
                            item = SimpleNamespace(size=len(data), descriptor=stream.fileno(), reference="fixture")
                            result, = module_shannon.ShannonPilot(budget)("shannon_pilot", item,
                                                                         {"sample_bytes": sample})
                        fields = result["fields"]
                        self.assertEqual(fields["state"], legacy[0])
                        self.assertEqual(fields["sample_bytes"], legacy[1])
                        self.assertEqual(fields["file_bytes"], len(data))
                        self.assertEqual(result["coverage"], {"examined": legacy[1], "total": legacy[1]})
                        self.assertEqual(budget.remaining, len(data)-legacy[1])
                        if legacy[2] is None:
                            self.assertNotIn("entropy", fields)
                        else:
                            self.assertAlmostEqual(fields["entropy"], legacy[2], places=12)
        self.assertEqual(len(launches), 20)
        self.assertGreater(max(launches), 2*1024**2)
