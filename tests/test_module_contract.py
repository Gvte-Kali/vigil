import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from vigil import storage, workflow_presets
from vigil.core import Manifest, discover
from vigil.module_contract import Finding


class ModuleContractTest(unittest.TestCase):
    def manifest(self, **overrides):
        label = {"fr": "Mesure", "en": "Measurement"}
        data = {
            "schema_version": 2, "api_version": 2, "id": "test.synthetic", "version": "1.0.0",
            "name": "Fixture", "category": "analysis", "capabilities": ["results.write"],
            "contract": {"scopes": ["source"], "progress": "items", "results": {
                "example": {"version": 1, "label": label, "columns": ["value"],
                            "fields": {"value": {"type": "integer", "minimum": 0, "label": label}}},
            }},
        }
        return {**data, **overrides}

    def test_manifest_discovery_and_legacy_launch_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "module.yaml").write_text(json.dumps(self.manifest()))
            (directory / "invalid.yaml").write_text(json.dumps(self.manifest(entrypoint="something.py")))
            results, errors = discover(directory)
            self.assertEqual(list(results), ["test.synthetic"])
            self.assertEqual(list(errors), ["invalid.yaml"])
            self.assertIsNone(results["test.synthetic"].entrypoint)

    def test_zero_is_valid_but_bool_and_unknown_values_are_not(self):
        module = Manifest.model_validate(self.manifest())
        base = {"schema_id": "example", "target": "source-1", "coverage": {"examined": 1, "total": 2}}
        finding = Finding.model_validate(dict(base, kind="measurement", fields={"value": 0}))
        self.assertEqual(finding.validate_for(module.contract), '{"value":0}')
        for kind, fields in (("measurement", {"value": True}), ("negative", {"value": 0}),
                             ("unavailable", {}), ("observation", {"unlisted": 1})):
            with self.subTest(kind=kind, fields=fields), self.assertRaises(ValueError):
                Finding.model_validate(dict(base, kind=kind, fields=fields)).validate_for(module.contract)

    def test_v8_lazy_catalogue_survives_v9_upgrade(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.sqlite"
            preset = {"version": 1, "name": "Fixture", "directory": None,
                      "steps": [{"engine": "entropy.shannon", "sample_bytes": 4}]}
            statements = (*storage.SCHEMA_V6, *storage.SOURCE_INDEX_DDL, *storage.WORKFLOW_DDL,
                          storage.GLOBAL_WORKFLOW_PRESETS_DDL)
            with sqlite3.connect(path) as connection:
                for statement in statements:
                    connection.execute(statement)
                connection.execute(f"PRAGMA application_id = {storage.APPLICATION_ID}")
                connection.execute("PRAGMA user_version = 8")
                connection.execute("INSERT INTO global_workflow_presets VALUES ('fixture', 1, 'A', 'date', ?)",
                                   (json.dumps(preset),))
            from vigil.database_backup import copy_database

            restored = path.with_name("restored.sqlite")
            self.assertEqual(copy_database(path, restored, restore=True)["schema_version"], 14)
            with sqlite3.connect(path) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 8)
            self.assertEqual(workflow_presets.list_global_presets(restored), [
                {"id": "fixture", "revision": 1, "preset": preset},
            ])
            self.assertEqual(workflow_presets.list_global_presets(path), [
                {"id": "fixture", "revision": 1, "preset": preset},
            ])
            with sqlite3.connect(path) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 14)
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_partial_result_accepts_missing_values_with_diagnostic(self):
        module = Manifest.model_validate(self.manifest())
        finding = Finding.model_validate({
            "schema_id": "example", "target": "source-1", "kind": "partial",
            "coverage": {"examined": 1, "total": 2},
            "diagnostic": {"code": "read_limit", "message": "Read limit reached"},
        })
        self.assertEqual(finding.validate_for(module.contract), "{}")

    def test_backup_copies_committed_wal_state_and_refuses_overwrite(self):
        from vigil.database_backup import copy_database

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            state, backup, restored = (directory / name for name in ("state", "backup", "restored"))
            with storage.database(state) as connection:
                first = storage.create_case(connection, "Fixture", "Analyst")
            with sqlite3.connect(state) as connection:
                connection.execute("PRAGMA journal_mode = WAL")
                connection.execute("INSERT INTO cases VALUES ('later', 'Later', NULL, NULL, 'date')")
                connection.commit()
                copy_database(state, backup)
                self.assertEqual(copy_database(backup, restored, restore=True)["schema_version"], 14)
            with storage.database(restored) as connection:
                self.assertEqual(storage.require_active_case(connection, first)["name"], "Fixture")
                self.assertEqual(storage.require_active_case(connection, "later")["name"], "Later")
            with self.assertRaises(FileExistsError):
                copy_database(backup, restored, restore=True)

    def test_restore_rejects_foreign_keys_before_publishing(self):
        from vigil.database_backup import copy_database

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            state, target = directory / "state", directory / "restore"
            with storage.database(state):
                pass
            with sqlite3.connect(state) as connection:
                connection.execute("INSERT INTO sources VALUES ('nonexistent', 'id', 'block', 'date')")
            with self.assertRaisesRegex(ValueError, "foreign_key_check"):
                copy_database(state, target, restore=True)
            self.assertFalse(target.exists())

    def test_generic_batches_scope_and_archive_roundtrip(self):
        from vigil import module_archive, module_store
        from vigil.case_export import export_case
        from vigil.case_import import import_archive

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            state = directory / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
                other = storage.create_case(connection, "Other", "Analyst")
            manifest = self.manifest()
            run = module_store.start_run(state, case, "Analyst", manifest,
                                         {"kind": "source", "references": ["source-1"]}, {},
                                         {"method": "synthetic"})
            finding = {
                "schema_id": "example", "target": "source-1", "kind": "measurement",
                "coverage": {"examined": 1, "total": 1}, "fields": {"value": 0},
            }
            with self.assertRaisesRegex(ValueError, "authorized scope"):
                module_store.append_results(state, case, run, [finding, dict(finding, target="other")])
            self.assertEqual(module_store.list_results(state, case, run)["results"], [])
            with self.assertRaisesRegex(ValueError, "not writable"):
                module_store.append_results(state, other, run, [finding])
            with self.assertRaisesRegex(ValueError, "batch size"):
                module_store.append_results(state, case, run, [finding] * 129)
            module_store.append_results(state, case, run, [finding, finding])
            with self.assertRaisesRegex(ValueError, "unfinished"):
                export_case(state, case, "Analyst", directory)
            module_store.finish_run(state, case, run, "Analyst", "completed")
            with self.assertRaisesRegex(ValueError, "not writable"):
                module_store.append_results(state, case, run, [finding])
            with self.assertRaisesRegex(ValueError, "unknown or unfinished"):
                module_store.qualify_result(state, other, run, 2, "Reviewer", "Outside case")
            module_store.qualify_result(state, case, run, 2, "Reviewer", "Verified")
            expected = module_store.list_results(state, case, run, after=1, limit=1)
            self.assertEqual(expected["results"][0]["position"], 2)
            exported = export_case(state, case, "Analyst", directory)
            restored = import_archive(state, exported.archive, "Analyst")
            self.assertEqual(restored["schema_version"], 6)
            self.assertNotEqual(case, restored["case_id"])
            restored_results = module_store.list_results(state, restored["case_id"], run, after=1, limit=1)
            self.assertEqual(restored_results["run"]["manifest"], expected["run"]["manifest"])
            actual = restored_results["results"][0]
            self.assertEqual(actual["case_id"], restored["case_id"])
            self.assertEqual(actual["payload"], {"value": 0})
            self.assertEqual(actual["qualifications"], expected["results"][0]["qualifications"])
            self.assertEqual(actual["qualifications"][0]["operator"], "Reviewer")
            from typer.testing import CliRunner
            from vigil.cli import app

            result = CliRunner().invoke(app, ["--json", "analysis", "module-results", restored["case_id"],
                                              run, "--db", str(state), "--after", "1", "--limit", "1"])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertEqual(json.loads(result.stdout), restored_results)
            with storage.database(state) as connection:
                graph = module_archive.export_graph(connection, case, limit=1_000_000)
            graph[0]["results"][0]["schema_version"] = 2
            with self.assertRaisesRegex(ValueError, "schema version"):
                module_archive.restore_graph(graph)

    def test_v9_migration_preserves_existing_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.sqlite"
            with sqlite3.connect(path) as connection:
                for statement in (*storage.SCHEMA_V6, *storage.SOURCE_INDEX_DDL,
                                  *storage.WORKFLOW_DDL, storage.GLOBAL_WORKFLOW_PRESETS_DDL):
                    connection.execute(statement)
                connection.execute(f"PRAGMA application_id = {storage.APPLICATION_ID}")
                connection.execute("PRAGMA user_version = 9")
                connection.execute("INSERT INTO cases VALUES ('fixture', 'Old', NULL, NULL, 'date')")
            with storage.database(path) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 14)
                self.assertEqual(storage.require_active_case(connection, "fixture")["name"], "Old")
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_runs").fetchone()[0], 0)

    def test_concurrent_batches_allocate_distinct_positions(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        from vigil import module_store

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            run = module_store.start_run(state, case, "Analyst", self.manifest(),
                                         {"kind": "source", "references": ["source-1"]}, {},
                                         {"method": "synthetic"})
            barrier = Barrier(2)

            def write(value):
                finding = {"schema_id": "example", "target": "source-1", "kind": "measurement",
                           "coverage": {"examined": 1}, "fields": {"value": value}}
                barrier.wait(timeout=5)
                return module_store.append_results(state, case, run, [finding] * 16)

            with ThreadPoolExecutor(2) as pool:
                self.assertEqual(list(pool.map(write, (0, 1))), [16, 16])
            rows = module_store.list_results(state, case, run)["results"]
            self.assertEqual([row["position"] for row in rows], list(range(1, 33)))
            self.assertEqual(sorted(row["payload"]["value"] for row in rows), [0] * 16 + [1] * 16)

    def test_plan_steps_are_ordered_and_roundtrip_to_a_new_case(self):
        from vigil import module_archive, module_plans, module_store, plan_archive
        from vigil.case_export import export_case
        from vigil.case_import import import_archive

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            state = directory / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            manifest = self.manifest()
            scope = {"kind": "source", "references": ["source-1"]}
            step = {"module_id": manifest["id"], "module_version": manifest["version"], "parameters": {}}
            plan = module_plans.start_plan(state, case, "Analyst", {
                "workflow_id": "a" * 32, "revision": 3, "steps": [step, step],
            }, scope)

            def start(position):
                return module_store.start_run(state, case, "Analyst", manifest, scope, {},
                                              {"method": "synthetic"}, plan_step=(plan, position))

            with self.assertRaisesRegex(ValueError, "out of order"):
                start(2)
            with storage.database(state) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_runs").fetchone()[0], 0)
            first = start(1)
            with self.assertRaisesRegex(ValueError, "out of order"):
                start(2)
            module_store.finish_run(state, case, first, "Analyst", "completed")
            with self.assertRaisesRegex(ValueError, "every step"):
                module_plans.finish_plan(state, case, plan, "Analyst", "completed")
            second = start(2)
            module_store.finish_run(state, case, second, "Analyst", "completed")
            module_plans.finish_plan(state, case, plan, "Analyst", "completed")
            exported = export_case(state, case, "Analyst", directory)
            restored = import_archive(state, exported.archive, "Analyst")
            self.assertEqual(restored["schema_version"], 7)
            self.assertNotEqual(restored["case_id"], case)
            with storage.database(state) as connection:
                plans = plan_archive.export_plans(connection, restored["case_id"], limit=1_000_000)
                runs = module_archive.export_graph(connection, restored["case_id"], limit=1_000_000)
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(plans[0]["runs"], [first, second])
            self.assertEqual(json.loads(plans[0]["definition"])["revision"], 3)
            plans[0]["runs"][0] = "f" * 32
            with self.assertRaisesRegex(ValueError, "archived module plan graph"):
                plan_archive.restore_plans(plans, runs)


    def test_recover_plan_preserves_finished_steps_and_committed_findings(self):
        from contextlib import nullcontext
        from unittest.mock import patch
        from vigil import device_manager, module_plans, module_store, plan_archive
        from vigil.case_export import export_case
        from vigil.case_import import import_archive

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            state = directory / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
                other = storage.create_case(connection, "Other", "Analyst")
            manifest = self.manifest()
            scope = {"kind": "source", "references": ["source-1"]}
            step = {"module_id": manifest["id"], "module_version": manifest["version"], "parameters": {}}
            plan = module_plans.start_plan(state, case, "Analyst", {
                "workflow_id": "a" * 32, "revision": 1, "steps": [step, step, step],
            }, scope)

            def start(position):
                return module_store.start_run(state, case, "Analyst", manifest, scope, {},
                                              {"method": "synthetic"}, plan_step=(plan, position))

            first = start(1)
            module_store.finish_run(state, case, first, "Analyst", "completed")
            second = start(2)
            finding = {"schema_id": "example", "target": "source-1", "kind": "measurement",
                       "coverage": {"examined": 1, "total": 2}, "fields": {"value": 7}}
            module_store.append_results(state, case, second, [finding])
            with self.assertRaisesRegex(ValueError, "worker has stopped"):
                module_plans.recover_plan(state, case, plan, "Reviewer")
            with patch.object(device_manager, "device_lease", side_effect=BlockingIOError("busy")):
                with self.assertRaises(BlockingIOError):
                    module_plans.recover_plan(state, case, plan, "Reviewer", worker_stopped=True)
            with patch.object(device_manager, "device_lease", return_value=nullcontext()):
                with self.assertRaisesRegex(ValueError, "no unfinished"):
                    module_plans.recover_plan(state, other, plan, "Reviewer", worker_stopped=True)
                # Failed audit must roll back both run and plan updates.
                with patch.object(storage, "audit", side_effect=ValueError("audit failure")):
                    with self.assertRaisesRegex(ValueError, "audit failure"):
                        module_plans.recover_plan(state, case, plan, "Reviewer", worker_stopped=True)
                self.assertEqual(module_store.list_results(state, case, second)["run"]["state"], "running")
                result = module_plans.recover_plan(state, case, plan, "Reviewer", worker_stopped=True)
                self.assertEqual(result["interrupted_runs"], [second])
                with self.assertRaisesRegex(ValueError, "no unfinished"):
                    module_plans.recover_plan(state, case, plan, "Reviewer", worker_stopped=True)
            self.assertEqual(module_store.list_results(state, case, first)["run"]["state"], "completed")
            saved = module_store.list_results(state, case, second)
            self.assertEqual(saved["run"]["state"], "interrupted")
            self.assertEqual(saved["results"][0]["payload"], {"value": 7})
            with self.assertRaisesRegex(ValueError, "not writable"):
                module_store.append_results(state, case, second, [finding])
            exported = export_case(state, case, "Reviewer", directory)
            restored = import_archive(state, exported.archive, "Reviewer")
            with storage.database(state) as connection:
                restored_plans = plan_archive.export_plans(connection, restored["case_id"], limit=1_000_000)
                self.assertEqual(restored_plans[0]["state"], "interrupted")
                self.assertEqual(restored_plans[0]["runs"], [first, second])
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(module_store.list_results(state, restored["case_id"], second)["results"][0]["payload"],
                             {"value": 7})


    def test_artifact_integrity_budget_and_case_scope(self):
        import io
        from vigil import module_artifacts, module_store
        from vigil.case_export import export_case

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            state = directory / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
                other = storage.create_case(connection, "Other", "Analyst")
            run = module_store.start_run(state, case, "Analyst", self.manifest(),
                                         {"kind": "source", "references": ["source-1"]}, {},
                                         {"method": "synthetic"})
            with self.assertRaisesRegex(ValueError, "byte budget"):
                module_artifacts.publish_artifact(state, case, run, "Analyst", "Fixture",
                                                  io.BytesIO(b"abc"), max_bytes=2)
            artifact = module_artifacts.publish_artifact(state, case, run, "Analyst", "Fixture",
                                                         io.BytesIO(b"abc"), max_bytes=3)
            root = storage.case_storage_directory(state, case)
            path = root / artifact["relative_path"]
            self.assertEqual(path.read_bytes(), b"abc")
            self.assertEqual(path.stat().st_mode & 0o777, 0o400)
            self.assertEqual(list(path.parent.iterdir()), [path])
            self.assertEqual(module_artifacts.verify_artifact(state, case, artifact["id"]), artifact)
            with self.assertRaisesRegex(ValueError, "unknown artifact"):
                module_artifacts.verify_artifact(state, other, artifact["id"])
            module_store.finish_run(state, case, run, "Analyst", "completed")
            with self.assertRaisesRegex(ValueError, "not writable"):
                module_artifacts.publish_artifact(state, case, run, "Analyst", "Late",
                                                  io.BytesIO(b"abc"), max_bytes=3)
            from vigil.case_import import import_archive
            exported = export_case(state, case, "Analyst", directory)
            restored = import_archive(state, exported.archive, "Reviewer")
            self.assertEqual(restored["schema_version"], 8)
            verified = module_artifacts.verify_artifact(state, restored["case_id"], artifact["id"])
            self.assertEqual(verified, dict(artifact, case_id=restored["case_id"]))
            orphan = path.parent / (".pending-" + "a" * 32)
            orphan.write_bytes(b"partial")
            with self.assertRaisesRegex(ValueError, "unreconciled artifact"):
                export_case(state, case, "Analyst", directory)
            self.assertEqual(orphan.read_bytes(), b"partial")
            orphan.unlink()
            path.chmod(0o600)
            path.write_bytes(b"xyz")
            path.chmod(0o400)
            with self.assertRaisesRegex(ValueError, "integrity"):
                module_artifacts.verify_artifact(state, case, artifact["id"])
            path.unlink()
            path.symlink_to(state)
            with self.assertRaises(OSError):
                module_artifacts.verify_artifact(state, case, artifact["id"])
            with storage.database(state) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_artifacts WHERE case_id = ?", (case,)).fetchone()[0], 1)
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_v11_artifact_migration_preserves_existing_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.sqlite"
            with sqlite3.connect(path) as connection:
                for statement in (*storage.SCHEMA_V6, *storage.SOURCE_INDEX_DDL,
                                  *storage.WORKFLOW_DDL, storage.GLOBAL_WORKFLOW_PRESETS_DDL,
                                  *storage.MODULE_DDL, *storage.PLAN_DDL):
                    connection.execute(statement)
                connection.execute(f"PRAGMA application_id = {storage.APPLICATION_ID}")
                connection.execute("PRAGMA user_version = 11")
                connection.execute("INSERT INTO cases VALUES ('fixture', 'Old', NULL, NULL, 'date')")
            with storage.database(path) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 14)
                self.assertEqual(storage.require_active_case(connection, "fixture")["name"], "Old")
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_artifacts").fetchone()[0], 0)
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])


    def test_artifact_reconciliation_preserves_uncommitted_and_committed_bytes(self):
        import io
        import os
        import fcntl
        from vigil import module_artifacts, module_store

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            run = module_store.start_run(state, case, "Analyst", self.manifest(),
                                         {"kind": "source", "references": ["source-1"]}, {},
                                         {"method": "synthetic"})
            artifact = module_artifacts.publish_artifact(state, case, run, "Analyst", "Fixture",
                                                         io.BytesIO(b"abc"), max_bytes=3)
            root = storage.case_storage_directory(state, case)
            final = root / artifact["relative_path"]
            self.assertTrue(module_artifacts.inspect_artifacts(state, case, run)["clean"])
            pending = final.parent / (".pending-" + "a" * 32)
            pending.write_bytes(b"partial")
            orphan = final.parent / ("b" * 32)
            orphan.write_bytes(b"uncommitted")
            redundant = final.parent / (".pending-" + artifact["id"])
            os.link(final, redundant)
            with module_artifacts.artifact_directory(root, run) as fd:
                fcntl.flock(fd, fcntl.LOCK_EX)
                with self.assertRaises(BlockingIOError):
                    module_artifacts.inspect_artifacts(state, case, run)
            result = module_artifacts.inspect_artifacts(state, case, run)
            self.assertEqual({row["name"]: row["state"] for row in result["issues"]},
                             {pending.name: "uncommitted_pending", orphan.name: "orphan",
                              redundant.name: "redundant_pending"})
            self.assertFalse(result["clean"])
            self.assertEqual(pending.read_bytes(), b"partial")
            self.assertEqual(orphan.read_bytes(), b"uncommitted")
            self.assertEqual(redundant.read_bytes(), b"abc")
            final.unlink()
            result = module_artifacts.inspect_artifacts(state, case, run)
            self.assertIn({"name": artifact["id"], "state": "missing"}, result["issues"])
            self.assertEqual(redundant.read_bytes(), b"abc")
            repaired = module_artifacts.inspect_artifacts(state, case, run, operator="Reviewer", repair=True)
            self.assertEqual(final.read_bytes(), b"abc")
            self.assertFalse(redundant.exists())
            self.assertEqual({row["state"] for row in repaired["issues"]}, {"orphan", "uncommitted_pending"})
            self.assertEqual(module_artifacts.verify_artifact(state, case, artifact["id"]), artifact)
            self.assertEqual(module_artifacts.inspect_artifacts(state, case, run, operator="Reviewer",
                                                               repair=True)["repaired"], [])
            with storage.database(state) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_artifacts").fetchone()[0], 1)


    def test_report_freezes_exact_runs_qualifications_and_workflow_order(self):
        from vigil import module_plans, module_reports, module_store
        from vigil.case_export import export_case

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            state = directory / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
                other = storage.create_case(connection, "Other", "Analyst")
            manifest = self.manifest()
            scope = {"kind": "source", "references": ["source-1"]}
            step = {"module_id": manifest["id"], "module_version": manifest["version"], "parameters": {}}
            plan = module_plans.start_plan(state, case, "Analyst", {
                "workflow_id": "a" * 32, "revision": 1, "steps": [step, step],
            }, scope)
            first = module_store.start_run(state, case, "Analyst", manifest, scope, {},
                                           {"method": "synthetic"}, plan_step=(plan, 1))
            finding = {"schema_id": "example", "target": "source-1", "kind": "measurement",
                       "coverage": {"examined": 1, "total": 1}, "fields": {"value": 7}}
            module_store.append_results(state, case, first, [finding])

            def freeze(**kwargs):
                return module_reports.freeze_report(state, case, "Reviewer", renderer_version="1",
                                                    language="fr", **kwargs)

            with self.assertRaisesRegex(ValueError, "unfinished"):
                freeze(kind="selected", run_ids=[first])
            module_store.finish_run(state, case, first, "Analyst", "completed")
            module_store.qualify_result(state, case, first, 1, "Reviewer", "Initial")
            report = freeze(kind="selected", run_ids=[first])
            old = module_reports.read_selection(state, case, report)
            self.assertEqual(old["items"][0]["qualifications"][0]["assessment"], "Initial")
            module_store.qualify_result(state, case, first, 1, "Reviewer", "Later")
            self.assertEqual(module_reports.read_selection(state, case, report), old)
            with self.assertRaisesRegex(ValueError, "duplicate"):
                freeze(kind="selected", run_ids=[first, first])
            with self.assertRaisesRegex(ValueError, "unfinished"):
                freeze(kind="workflow", plan_id=plan)
            second = module_store.start_run(state, case, "Analyst", manifest, scope, {},
                                            {"method": "synthetic"}, plan_step=(plan, 2))
            module_store.finish_run(state, case, second, "Analyst", "completed")
            module_plans.finish_plan(state, case, plan, "Analyst", "completed")
            full = module_reports.read_selection(state, case, freeze(kind="workflow", plan_id=plan))
            self.assertEqual([item["run_id"] for item in full["items"]], [first, second])
            self.assertEqual(len(full["items"][0]["qualifications"]), 2)
            with self.assertRaisesRegex(ValueError, "unknown report"):
                module_reports.read_selection(state, other, report)
            with self.assertRaisesRegex(ValueError, "unfinished"):
                module_reports.freeze_report(state, other, "Reviewer", kind="selected", renderer_version="1",
                                             language="fr", run_ids=[first])
            from vigil.case_import import import_archive
            exported = export_case(state, case, "Analyst", directory)
            restored = import_archive(state, exported.archive, "Reviewer")
            self.assertEqual(restored["schema_version"], 8)
            actual = module_reports.read_selection(state, restored["case_id"], report)
            expected = dict(old, case_id=restored["case_id"])
            expected["items"] = [dict(item, case_id=restored["case_id"]) for item in old["items"]]
            self.assertEqual(actual, expected)
            again = export_case(state, restored["case_id"], "Reviewer", directory)
            self.assertTrue(again.archive.is_file())
            with storage.database(state) as connection:
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_v12_report_migration_preserves_existing_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.sqlite"
            with sqlite3.connect(path) as connection:
                for statement in (*storage.SCHEMA_V6, *storage.SOURCE_INDEX_DDL,
                                  *storage.WORKFLOW_DDL, storage.GLOBAL_WORKFLOW_PRESETS_DDL,
                                  *storage.MODULE_DDL, *storage.PLAN_DDL, *storage.ARTIFACT_DDL):
                    connection.execute(statement)
                connection.execute(f"PRAGMA application_id = {storage.APPLICATION_ID}")
                connection.execute("PRAGMA user_version = 12")
                connection.execute("INSERT INTO cases VALUES ('fixture', 'Old', NULL, NULL, 'date')")
            with storage.database(path) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 14)
                self.assertEqual(storage.require_active_case(connection, "fixture")["name"], "Old")
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_reports").fetchone()[0], 0)
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])


    def test_generic_selection_requires_verified_scope_and_preserves_history(self):
        from vigil.module_selection import select

        base = {"case_id": "case", "module_id": "test.synthetic", "module_version": "1.0.0",
                "manifest": "{}", "parameters": "{}", "provenance": '{"method":"synthetic"}',
                "scope": '{"kind":"source","references":["same-label"]}',
                "state": "completed", "has_findings": True, "diagnostic": None}
        first = dict(base, id="a", ended_at="2026-12-09T09:00:00+00:00")
        second = dict(base, id="b", ended_at="2026-12-09T11:00:00+01:00")
        partial = dict(base, id="c", ended_at="2026-12-09T10:30:00+00:00",
                       state="partial", diagnostic="read error")
        other = dict(base, id="d", ended_at="2026-12-09T12:00:00+00:00")
        rows = [first, second, partial, other]
        self.assertEqual(len(select(rows)), 4)
        keys = {"a": "verified-scope-1", "b": "verified-scope-1",
                "c": "verified-scope-1", "d": "verified-scope-2"}
        selected = select(rows, verified_keys=keys)
        self.assertEqual([row["id"] for row in selected], ["d", "b"])
        self.assertEqual(selected[1]["newer_attempt"]["id"], "c")
        self.assertEqual(selected[1]["newer_attempt"]["diagnostic"], "read error")
        self.assertEqual(selected[1]["attempt_count"], 3)
        self.assertNotIn("newer_attempt", second)
        different = dict(second, parameters='{"profile":"deep"}')
        self.assertEqual(len(select([first, different], verified_keys=keys)), 2)
        tied = dict(second, ended_at=first["ended_at"])
        self.assertEqual(select([first, tied], verified_keys=keys)[0]["id"], "b")
        self.assertEqual(select([partial], verified_keys=keys)[0]["id"], "c")

    def test_generic_case_selection_does_not_infer_verified_identity(self):
        from vigil import module_selection, module_store

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
                other = storage.create_case(connection, "Other", "Analyst")
            def start(owner):
                return module_store.start_run(state, owner, "Analyst", self.manifest(),
                                              {"kind": "source", "references": ["same-label"]}, {},
                                              {"method": "synthetic"})
            first, second, running, foreign = start(case), start(case), start(case), start(other)
            for owner, run in ((case, first), (case, second), (other, foreign)):
                module_store.finish_run(state, owner, run, "Analyst", "completed")
            with storage.database(state) as connection:
                self.assertEqual({row["id"] for row in module_selection.case_selection(connection, case)},
                                 {first, second})


    def test_m2_storage_end_to_end_with_backup_and_portable_restore(self):
        import io
        from contextlib import nullcontext
        from unittest.mock import patch
        from vigil import device_manager, module_artifacts, module_plans, module_reports, module_store
        from vigil.case_export import export_case
        from vigil.case_import import import_archive
        from vigil.database_backup import copy_database
        from vigil.reference_archive import export_references

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            state = directory / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Integrated storage fixture", "Analyst")
            manifest = self.manifest()
            scope = {"kind": "source", "references": ["source-1"]}
            step = {"module_id": manifest["id"], "module_version": manifest["version"], "parameters": {}}
            plan = module_plans.start_plan(state, case, "Analyst", {
                "workflow_id": "a" * 32, "revision": 1, "steps": [step, step, step],
            }, scope)
            first = module_store.start_run(state, case, "Analyst", manifest, scope, {},
                                           {"method": "synthetic"}, plan_step=(plan, 1))
            finding = {"schema_id": "example", "target": "source-1", "kind": "measurement",
                       "coverage": {"examined": 1, "total": 1}, "fields": {"value": 7}}
            module_store.append_results(state, case, first, [finding] * 128)
            artifact = module_artifacts.publish_artifact(state, case, first, "Analyst", "Fixture",
                                                         io.BytesIO(b"storage fixture"), max_bytes=1024)
            module_store.finish_run(state, case, first, "Analyst", "completed")
            module_store.qualify_result(state, case, first, 128, "Reviewer", "Initial")
            second = module_store.start_run(state, case, "Analyst", manifest, scope, {},
                                            {"method": "synthetic"}, plan_step=(plan, 2))
            module_store.append_results(state, case, second, [finding])
            with patch.object(device_manager, "device_lease", return_value=nullcontext()):
                module_plans.recover_plan(state, case, plan, "Reviewer", worker_stopped=True)
            report = module_reports.freeze_report(state, case, "Reviewer", kind="workflow", plan_id=plan,
                                                  renderer_version="1", language="fr")
            module_store.qualify_result(state, case, first, 128, "Reviewer", "Later")
            with storage.database(state) as connection:
                expected = export_references(connection, case)
            backup = directory / "backup.sqlite"
            restored_db = directory / "restored.sqlite"
            self.assertEqual(copy_database(state, backup)["schema_version"], 14)
            self.assertEqual(copy_database(backup, restored_db, restore=True)["schema_version"], 14)
            with storage.database(restored_db) as connection:
                self.assertEqual(export_references(connection, case), expected)
                self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            # SQLite backup preserves references, not external content. The
            # portable archive is what transfers the complete case custody.
            exported = export_case(state, case, "Analyst", directory)
            fresh = directory / "fresh"
            fresh.mkdir()
            imported_db = fresh / "cases.sqlite"
            imported = import_archive(imported_db, exported.archive, "Reviewer")
            owner = imported["case_id"]
            self.assertEqual(imported["schema_version"], 8)
            self.assertEqual(module_artifacts.verify_artifact(imported_db, owner, artifact["id"])["sha256"],
                             artifact["sha256"])
            self.assertTrue(module_artifacts.inspect_artifacts(imported_db, owner, first)["clean"])
            self.assertEqual(module_store.list_results(imported_db, owner, second)["run"]["state"], "interrupted")
            self.assertEqual(module_store.list_results(imported_db, owner, first, after=127)["results"][0]["position"], 128)
            frozen = module_reports.read_selection(imported_db, owner, report)
            self.assertEqual([item["run_id"] for item in frozen["items"]], [first, second])
            self.assertEqual(frozen["items"][0]["qualifications"][0]["assessment"], "Initial")
            self.assertEqual(len(frozen["items"][0]["qualifications"]), 1)
            self.assertEqual(len(module_store.list_results(imported_db, owner, first, after=127)
                                 ["results"][0]["qualifications"]), 2)
            with storage.database(imported_db) as connection:
                self.assertEqual(export_references(connection, owner), expected)
                self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertTrue(export_case(imported_db, owner, "Reviewer", directory, name="roundtrip").archive.is_file())


    def test_module_catalogue_requires_exact_trusted_approval(self):
        from unittest.mock import patch
        from vigil.module_catalogue import Approval, Catalogue, manifest_digest

        manifest = Manifest.model_validate(self.manifest())
        self.assertEqual(Catalogue().evaluate(manifest)["reason"], "not_approved")
        approval = Approval(manifest.id, manifest.version, manifest_digest(manifest),
                            "synthetic_test", frozenset({"results.write"}))
        catalogue = Catalogue([approval])
        self.assertEqual(catalogue.require_approved(manifest), "synthetic_test")
        changed = Manifest.model_validate(self.manifest(name="Changed"))
        self.assertEqual(catalogue.evaluate(changed)["reason"], "manifest_changed")
        changed = Manifest.model_validate(self.manifest(version="1.0.1"))
        self.assertEqual(catalogue.evaluate(changed)["reason"], "not_approved")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            Catalogue([approval, approval])
        with self.assertRaisesRegex(ValueError, "invalid module approval"):
            Approval(manifest.id, manifest.version, manifest_digest(manifest),
                     "../engine", frozenset({"results.write"}))
        changed = Manifest.model_validate(self.manifest(capabilities=["results.write", "evidence.read"]))
        wrong = Approval(changed.id, changed.version, manifest_digest(changed),
                         "synthetic_test", frozenset({"results.write"}))
        self.assertEqual(Catalogue([wrong]).evaluate(changed)["reason"], "capability_mismatch")
        dependent = Manifest.model_validate(self.manifest(dependencies=["fixture-tool"]))
        policy = Approval(dependent.id, dependent.version, manifest_digest(dependent),
                          "synthetic_test", frozenset({"results.write"}))
        with patch("vigil.module_catalogue.shutil.which", return_value=None) as which:
            result = Catalogue([policy]).evaluate(dependent)
            self.assertEqual(result["reason"], "missing_dependencies")
            self.assertEqual(result["missing_dependencies"], ["fixture-tool"])
            which.assert_called_once_with("fixture-tool", path="/usr/bin:/bin")
        with self.assertRaisesRegex(ValueError, "approval denied"):
            Catalogue().require_approved(manifest)


    def test_supervisor_commits_only_revalidated_inputs_and_recovers_standalone(self):
        from contextlib import contextmanager, nullcontext
        from types import SimpleNamespace
        from unittest.mock import patch
        from vigil import device_manager, module_store, module_supervisor
        from vigil.module_catalogue import Approval, Catalogue, manifest_digest

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            manifest = Manifest.model_validate(self.manifest(capabilities=["evidence.read", "results.write"]))
            catalogue = Catalogue([Approval(manifest.id, manifest.version, manifest_digest(manifest),
                                            "synthetic_test", frozenset(manifest.capabilities))])
            scope = {"kind": "source", "references": ["first", "second"]}
            provenance = {"method": "synthetic"}
            @contextmanager
            def resolve(reference):
                yield SimpleNamespace(reference=reference)
                if reference == "second":
                    raise ValueError("input changed during analysis")
            def dispatch(engine, item, parameters):
                self.assertEqual(engine, "synthetic_test")
                return [{"schema_id": "example", "target": item.reference, "kind": "measurement",
                         "coverage": {"examined": 1, "total": 1}, "fields": {"value": 7}}]
            with patch.object(device_manager, "device_lease", return_value=nullcontext()):
                result = module_supervisor.execute(state, case, "Analyst", manifest, scope, {}, provenance,
                                                   catalogue=catalogue, resolve=resolve, dispatch=dispatch)
                self.assertEqual(result["state"], "failed")
                self.assertEqual(result["diagnostic"], "input changed during analysis")
                rows = module_store.list_results(state, case, result["id"])
                self.assertEqual([row["target"] for row in rows["results"]], ["first"])
                with self.assertRaisesRegex(ValueError, "approval denied"):
                    module_supervisor.execute(state, case, "Analyst", manifest, scope, {}, provenance,
                                              catalogue=Catalogue(), resolve=resolve, dispatch=dispatch)
                run = module_store.start_run(state, case, "Analyst", manifest, scope, {}, provenance)
                module_store.append_results(state, case, run, dispatch("synthetic_test", SimpleNamespace(reference="first"), {}))
                with self.assertRaisesRegex(ValueError, "confirm"):
                    module_supervisor.recover_standalone(state, case, run, "Reviewer")
                self.assertEqual(module_supervisor.recover_standalone(state, case, run, "Reviewer",
                                                                       worker_stopped=True)["state"], "interrupted")
                self.assertEqual(len(module_store.list_results(state, case, run)["results"]), 1)
                with self.assertRaisesRegex(ValueError, "no unfinished"):
                    module_supervisor.recover_standalone(state, case, run, "Reviewer", worker_stopped=True)

    def test_supervisor_rejects_foreign_worker_results_and_handles_cancel(self):
        from contextlib import contextmanager, nullcontext
        from types import SimpleNamespace
        from unittest.mock import patch
        from vigil import device_manager, module_store, module_supervisor
        from vigil.module_catalogue import Approval, Catalogue, manifest_digest

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            manifest = Manifest.model_validate(self.manifest(capabilities=["evidence.read", "results.write"]))
            catalogue = Catalogue([Approval(manifest.id, manifest.version, manifest_digest(manifest),
                                            "synthetic_test", frozenset(manifest.capabilities))])
            @contextmanager
            def resolve(reference):
                yield SimpleNamespace(reference=reference)
            def foreign(engine, item, parameters):
                return [{"schema_id": "example", "target": "other", "kind": "measurement",
                         "coverage": {"examined": 1, "total": 1}, "fields": {"value": 7}}]
            def cancel(engine, item, parameters):
                raise KeyboardInterrupt
            with patch.object(device_manager, "device_lease", return_value=nullcontext()):
                for dispatch, expected in ((foreign, "failed"), (cancel, "cancelled")):
                    result = module_supervisor.execute(state, case, "Analyst", manifest,
                        {"kind": "source", "references": ["first", "other"]}, {}, {"method": "synthetic"},
                        catalogue=catalogue, resolve=resolve, dispatch=dispatch)
                    self.assertEqual(result["state"], expected)
                    self.assertEqual(module_store.list_results(state, case, result["id"])["results"], [])


    def test_supervisor_cumulative_result_budget_preserves_prior_commit(self):
        from contextlib import contextmanager, nullcontext
        from types import SimpleNamespace
        from unittest.mock import patch
        from vigil import device_manager, module_store, module_supervisor
        from vigil.module_catalogue import Approval, Catalogue, manifest_digest
        from vigil.module_contract import Finding

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            manifest = Manifest.model_validate(self.manifest(capabilities=["evidence.read", "results.write"]))
            catalogue = Catalogue([Approval(manifest.id, manifest.version, manifest_digest(manifest),
                                            "synthetic_test", frozenset(manifest.capabilities))])
            @contextmanager
            def resolve(reference):
                yield SimpleNamespace(reference=reference)
            def dispatch(engine, item, parameters):
                return [{"schema_id": "example", "target": item.reference, "kind": "measurement",
                         "coverage": {"examined": 1, "total": 1}, "fields": {"value": 7}}]
            budget = len(Finding.model_validate(dispatch(None, SimpleNamespace(reference="first"), {})[0])
                         .model_dump_json().encode())
            with patch.object(device_manager, "device_lease", return_value=nullcontext()), \
                 patch.object(module_supervisor, "MAX_RESULT_BYTES", budget):
                result = module_supervisor.execute(state, case, "Analyst", manifest,
                    {"kind": "source", "references": ["first", "second"]}, {}, {"method": "synthetic"},
                    catalogue=catalogue, resolve=resolve, dispatch=dispatch)
            self.assertEqual(result["state"], "failed")
            self.assertIn("cumulative result budget", result["diagnostic"])
            self.assertEqual([row["target"] for row in module_store.list_results(state, case, result["id"])["results"]],
                             ["first"])


    def test_supervisor_plan_preflight_order_and_failure(self):
        from contextlib import contextmanager, nullcontext
        from types import SimpleNamespace
        from unittest.mock import patch
        from vigil import device_manager, module_supervisor, module_store
        from vigil.module_catalogue import Approval, Catalogue, manifest_digest

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            manifest = Manifest.model_validate(self.manifest(capabilities=["evidence.read", "results.write"]))
            second = Manifest.model_validate(self.manifest(id="test.second", capabilities=["evidence.read", "results.write"]))
            manifests = {(m.id, m.version): m for m in (manifest, second)}
            provenance = {key: {"method": "synthetic"} for key in manifests}
            catalogue = Catalogue([Approval(m.id, m.version, manifest_digest(m), engine,
                                            frozenset(m.capabilities))
                                   for m, engine in ((manifest, "first_test"), (second, "second_test"))])
            definition = {"workflow_id": "a"*32, "revision": 1, "steps": [
                {"module_id": m.id, "module_version": m.version, "parameters": {}}
                for m in (manifest, second, manifest)]}
            scope = {"kind": "source", "references": ["fixture"]}
            calls = []
            @contextmanager
            def resolve(reference):
                yield SimpleNamespace(reference=reference)
            def dispatch(engine, item, parameters):
                calls.append(engine)
                if engine == "second_test":
                    raise ValueError("fixture failure")
                return [{"schema_id": "example", "target": item.reference, "kind": "measurement",
                         "coverage": {"examined": 1, "total": 1}, "fields": {"value": 7}}]
            with patch.object(device_manager, "device_lease", return_value=nullcontext()):
                with self.assertRaisesRegex(ValueError, "unavailable"):
                    module_supervisor.execute_plan(state, case, "Analyst", definition, scope,
                        catalogue=catalogue, manifests={(manifest.id, manifest.version): manifest},
                        provenances=provenance, resolve=resolve, dispatch=dispatch)
                self.assertEqual(calls, [])
                with storage.database(state) as connection:
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_plans").fetchone()[0], 0)
                result = module_supervisor.execute_plan(state, case, "Analyst", definition, scope,
                    catalogue=catalogue, manifests=manifests, provenances=provenance,
                    resolve=resolve, dispatch=dispatch)
                self.assertEqual(calls, ["first_test", "second_test"])
                self.assertEqual(result["state"], "failed")
                self.assertEqual(result["diagnostic"], "fixture failure")
                self.assertEqual([r["state"] for r in result["runs"]], ["completed", "failed"])
                self.assertEqual(len(module_store.list_results(state, case, result["runs"][0]["id"])["results"]), 1)
                with storage.database(state) as connection:
                    self.assertEqual(connection.execute("SELECT state FROM module_plans WHERE id=?",
                                                        (result["id"],)).fetchone()[0], "failed")
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_plan_steps").fetchone()[0], 2)


    def test_verified_input_identity_commits_with_findings_and_import_is_historical(self):
        from contextlib import contextmanager, nullcontext
        from unittest.mock import patch
        from vigil import device_manager, module_store, module_supervisor
        from vigil.module_inputs import ResolvedInput
        from vigil.module_catalogue import Approval, Catalogue, manifest_digest
        from vigil.case_export import export_case
        from vigil.case_import import import_archive

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            state = directory / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            manifest = Manifest.model_validate(self.manifest(capabilities=["evidence.read", "results.write"]))
            catalogue = Catalogue([Approval(manifest.id, manifest.version, manifest_digest(manifest),
                                            "synthetic_test", frozenset(manifest.capabilities))])
            first, second = "a"*64, "b"*64
            scope = {"kind": "source", "references": [first, second]}
            @contextmanager
            def resolve(reference):
                yield ResolvedInput(reference, 1, -1, reference)
                if reference == second:
                    raise ValueError("input changed")
            def dispatch(engine, item, parameters):
                return [{"schema_id": "example", "target": item.reference, "kind": "measurement",
                         "coverage": {"examined": 1, "total": 1}, "fields": {"value": 7}}]
            with patch.object(device_manager, "device_lease", return_value=nullcontext()):
                result = module_supervisor.execute(state, case, "Analyst", manifest, scope, {},
                    {"method": "synthetic"}, catalogue=catalogue, resolve=resolve, dispatch=dispatch)
            self.assertEqual(result["state"], "failed")
            def events(owner):
                with storage.database(state) as connection:
                    return [dict(row) for row in connection.execute(
                        """SELECT audit.details, archive_events.provenance FROM audit
                           LEFT JOIN archive_events USING(sequence)
                           WHERE audit.case_id=? AND audit.action='module.input.verified'""", (owner,))]
            event, = events(case)
            detail = json.loads(event["details"])
            self.assertEqual(detail, {"run_id": result["id"], "reference": first, "identity": first,
                                      "size": 1, "first_position": 1, "last_position": 1})
            self.assertIsNone(event["provenance"])
            self.assertEqual(len(module_store.list_results(state, case, result["id"])["results"]), 1)
            exported = export_case(state, case, "Analyst", directory)
            owner = import_archive(state, exported.archive, "Reviewer")["case_id"]
            imported, = events(owner)
            self.assertEqual(json.loads(imported["details"]), detail)
            self.assertIsNotNone(imported["provenance"])

    def test_verified_input_audit_failure_rolls_back_result_batch(self):
        from unittest.mock import patch
        from vigil import module_store

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            reference = "a"*64
            run = module_store.start_run(state, case, "Analyst", self.manifest(),
                {"kind": "source", "references": [reference]}, {}, {"method": "synthetic"})
            finding = {"schema_id": "example", "target": reference, "kind": "measurement",
                       "coverage": {"examined": 1, "total": 1}, "fields": {"value": 7}}
            verified = {"reference": reference, "identity": reference, "size": 1}
            with patch.object(storage, "audit", side_effect=RuntimeError("audit failure")):
                with self.assertRaisesRegex(RuntimeError, "audit failure"):
                    module_store.append_results(state, case, run, [finding],
                                                verified_input=verified, operator="Analyst")
            self.assertEqual(module_store.list_results(state, case, run)["results"], [])


    def test_abandoned_plan_after_real_core_process_exit(self):
        import subprocess
        import sys
        from contextlib import nullcontext
        from unittest.mock import patch
        from vigil import device_manager, module_plans, module_store

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Crash fixture", "Analyst")
            manifest = self.manifest()
            step = {"module_id": manifest["id"], "module_version": manifest["version"], "parameters": {}}
            definition = {"workflow_id": "a"*32, "revision": 1, "steps": [step, step, step]}
            scope = {"kind": "source", "references": ["source-1"]}
            # Fixed synthetic child, no external process or evidence targeted.
            child = r"""
import json, os, sys
from pathlib import Path
from vigil import module_plans, module_store
state, case, manifest, definition, scope = sys.argv[1:]
state = Path(state)
manifest, definition, scope = map(json.loads, (manifest, definition, scope))
plan = module_plans.start_plan(state, case, "Analyst", definition, scope)
finding = {"schema_id": "example", "target": "source-1", "kind": "measurement",
           "coverage": {"examined": 1, "total": 1}, "fields": {"value": 7}}
first = module_store.start_run(state, case, "Analyst", manifest, scope, {},
                               {"method": "synthetic"}, plan_step=(plan, 1))
module_store.append_results(state, case, first, [finding])
module_store.finish_run(state, case, first, "Analyst", "completed")
second = module_store.start_run(state, case, "Analyst", manifest, scope, {},
                                {"method": "synthetic"}, plan_step=(plan, 2))
module_store.append_results(state, case, second, [finding])
print(json.dumps({"plan": plan, "first": first, "second": second}), flush=True)
os._exit(73)
"""
            result = subprocess.run([sys.executable, "-c", child, str(state), case,
                                     json.dumps(manifest), json.dumps(definition), json.dumps(scope)],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 73, result.stderr)
            identifiers = json.loads(result.stdout)
            self.assertEqual(module_store.list_results(state, case, identifiers["second"])["run"]["state"], "running")
            with patch.object(device_manager, "device_lease", return_value=nullcontext()):
                recovered = module_plans.recover_plan(state, case, identifiers["plan"], "Reviewer",
                                                      worker_stopped=True)
            self.assertEqual(recovered["state"], "interrupted")
            self.assertEqual(recovered["interrupted_runs"], [identifiers["second"]])
            for key, expected in (("first", "completed"), ("second", "interrupted")):
                rows = module_store.list_results(state, case, identifiers[key])
                self.assertEqual(rows["run"]["state"], expected)
                self.assertEqual(len(rows["results"]), 1)
            with storage.database(state) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_plan_steps").fetchone()[0], 2)
                self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])


    def test_v13_input_registry_migration_preserves_existing_run(self):
        import sqlite3
        from vigil import module_store
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            run = module_store.start_run(state, case, "Analyst", self.manifest(),
                {"kind": "source", "references": ["fixture"]}, {}, {"method": "test"})
            module_store.finish_run(state, case, run, "Analyst", "completed")
            with sqlite3.connect(state) as connection:
                connection.execute("DROP TABLE module_run_inputs")
                connection.execute("PRAGMA user_version=13")
            with storage.database(state) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 14)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_run_inputs").fetchone()[0], 0)
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(module_store.list_results(state, case, run)["run"]["state"], "completed")


    def test_normalized_input_registry_paging_and_atomic_failure(self):
        import sqlite3
        from vigil import module_run_inputs, module_store
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            run = module_store.start_run(state, case, "Analyst", self.manifest(),
                {"kind": "source", "references": ["fixture"]}, {}, {"method": "test"})
            with self.assertRaises(sqlite3.IntegrityError):
                with storage.database(state) as connection:
                    module_run_inputs.freeze(connection, case, run,
                        ((str(i if i < 129 else 0), {"name": str(i)}) for i in range(130)))
            with storage.database(state) as connection:
                self.assertEqual(module_run_inputs.page(connection, case, run), [])
                self.assertEqual(module_run_inputs.freeze(connection, case, run,
                    ((str(i), {"name": str(i)}) for i in range(10000))), 10000)
                self.assertEqual(module_run_inputs.page(connection, "f"*32, run), [])
                with self.assertRaisesRegex(ValueError, "already frozen"):
                    module_run_inputs.freeze(connection, case, run, [("extra", {})])
                actual = []
                after = 0
                while True:
                    page = module_run_inputs.page(connection, case, run, after=after)
                    if not page:
                        break
                    self.assertLessEqual(len(page), 128)
                    actual.extend(row["reference"] for row in page)
                    after = page[-1]["position"]
                self.assertEqual(actual, [str(i) for i in range(10000)])
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])


    def test_registry_scope_digest_membership_and_archive_gate(self):
        from vigil import module_run_inputs, module_store, module_archive
        from vigil.module_contract import RegistryScope, InputScope
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            run = module_store.start_run(state, case, "Analyst", self.manifest(),
                {"kind": "source", "references": ["fixture"]}, {}, {"method": "test"})
            with storage.database(state) as connection:
                module_run_inputs.freeze(connection, case, run,
                    (("ref-"+str(i), {"name": str(i)}) for i in range(300)))
                original = module_run_inputs.descriptor(connection, case, run)
                scope = RegistryScope.model_validate({"kind": "source", **original})
                self.assertEqual(scope.count, 300)
                self.assertEqual(scope.representation, "registry_v1")
                self.assertTrue(module_run_inputs.contains(connection, case, run, "ref-299"))
                self.assertFalse(module_run_inputs.contains(connection, case, run, "unknown"))
                self.assertFalse(module_run_inputs.contains(connection, "f"*32, run, "ref-299"))
                with self.assertRaises(ValueError):
                    InputScope.model_validate(scope.model_dump())
                connection.execute("UPDATE module_run_inputs SET context='{}' WHERE case_id=? AND run_id=? AND position=300",
                                   (case, run))
                self.assertNotEqual(module_run_inputs.descriptor(connection, case, run), original)
                connection.execute("DELETE FROM module_run_inputs WHERE case_id=? AND run_id=? AND position=2",
                                   (case, run))
                with self.assertRaisesRegex(ValueError, "non-contiguous"):
                    module_run_inputs.descriptor(connection, case, run)
            module_store.finish_run(state, case, run, "Analyst", "completed")
            with storage.database(state) as connection:
                with self.assertRaisesRegex(ValueError, "newer archive format"):
                    module_archive.export_graph(connection, case, limit=16*1024**2)


    def test_normalized_archive_roundtrip_and_reject_tampering(self):
        import copy
        from vigil import module_run_inputs, module_store, module_archive
        from vigil.module_contract import RegistryScope
        from vigil.case_export import export_case
        from vigil.case_import import import_archive, verify_archive

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            run = module_store.start_run(state, case, "Analyst", self.manifest(),
                {"kind": "source", "references": ["ref-299"]}, {}, {"method": "test"})
            module_store.append_results(state, case, run, [{
                "schema_id": "example", "target": "ref-299", "kind": "measurement",
                "coverage": {"examined": 1, "total": 1}, "fields": {"value": 7}}])
            with storage.database(state) as connection:
                module_run_inputs.freeze(connection, case, run,
                    (("ref-"+str(i), {"name": str(i)}) for i in range(300)))
                scope = RegistryScope(kind="source", **module_run_inputs.descriptor(connection, case, run))
                connection.execute("UPDATE module_runs SET scope=? WHERE case_id=? AND id=?",
                                   (scope.model_dump_json(), case, run))
            module_store.finish_run(state, case, run, "Analyst", "partial")
            with storage.database(state) as connection:
                graph = module_archive.export_graph(connection, case, limit=32*1024**2)
            self.assertEqual(len(graph[0]["inputs"]), 300)
            module_archive.restore_graph(graph, allow_registry=True)
            with self.assertRaisesRegex(ValueError, "schema 9"):
                module_archive.restore_graph(graph)
            for mutation in ("context", "missing", "duplicate", "target"):
                bad = copy.deepcopy(graph)
                if mutation == "context":
                    bad[0]["inputs"][0]["context"] = {}
                elif mutation == "missing":
                    bad[0]["inputs"].pop()
                elif mutation == "duplicate":
                    bad[0]["inputs"][1]["reference"] = bad[0]["inputs"][0]["reference"]
                else:
                    bad[0]["results"][0]["target"] = "foreign"
                with self.assertRaises(ValueError):
                    module_archive.restore_graph(bad, allow_registry=True)
            exported = export_case(state, case, "Analyst", root)
            imported = import_archive(state, exported.archive, "Reviewer")["case_id"]
            with storage.database(state) as connection:
                self.assertEqual(module_archive.export_graph(connection, imported, limit=32*1024**2), graph)
                self.assertEqual(module_run_inputs.descriptor(connection, imported, run),
                                 {"count": scope.count, "sha256": scope.sha256})
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])


    def test_normalized_writer_atomic_creation_and_membership(self):
        import sqlite3
        from vigil import module_store, module_run_inputs
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            with self.assertRaises(sqlite3.IntegrityError):
                module_store.start_registry_run(state, case, "Analyst", self.manifest(),
                    "source", {}, {"method": "test"}, [("same", {}), ("same", {})])
            with storage.database(state) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_runs").fetchone()[0], 0)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_run_inputs").fetchone()[0], 0)
            run = module_store.start_registry_run(state, case, "Analyst", self.manifest(),
                "source", {}, {"method": "test"},
                ((f"ref-{i}", {"name": str(i)}) for i in range(300)))
            def finding(target):
                return {"schema_id": "example", "target": target, "kind": "measurement",
                        "coverage": {"examined": 1, "total": 1}, "fields": {"value": 7}}
            with self.assertRaisesRegex(ValueError, "outside the authorized scope"):
                module_store.append_results(state, case, run, [finding("ref-299"), finding("foreign")])
            self.assertEqual(module_store.list_results(state, case, run)["results"], [])
            module_store.append_results(state, case, run, [finding("ref-299")],
                verified_input={"reference": "ref-299", "identity": "a"*64, "size": 1}, operator="Analyst")
            page = module_store.list_results(state, case, run)
            self.assertEqual(page["run"]["scope"]["count"], 300)
            self.assertEqual(page["results"][0]["input_context"], {"name": "299"})
            with storage.database(state) as connection:
                descriptor = module_run_inputs.descriptor(connection, case, run)
                self.assertEqual(descriptor["sha256"], page["run"]["scope"]["sha256"])
            module_store.finish_run(state, case, run, "Analyst", "partial")
            with self.assertRaises(ValueError):
                module_store.append_results(state, case, run, [finding("ref-1")])


    def test_registry_supervisor_crosses_page_and_preserves_partial_failure(self):
        from contextlib import contextmanager, nullcontext
        from unittest.mock import patch
        from vigil import module_supervisor, module_store, module_inputs, device_manager
        from vigil.module_catalogue import Catalogue, Approval, manifest_digest
        from vigil.core import Manifest
        manifest = Manifest.model_validate(self.manifest(capabilities=["evidence.read", "results.write"]))
        catalogue = Catalogue([Approval(manifest.id, manifest.version, manifest_digest(manifest),
                                        "fixture", frozenset(manifest.capabilities))])
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "cases.sqlite"
            with storage.database(state) as connection:
                case = storage.create_case(connection, "Fixture", "Analyst")
            seen = []
            @contextmanager
            def resolve(reference, context):
                self.assertEqual(context["name"], reference)
                yield module_inputs.ResolvedInput(reference, 1, -1, "a"*64)
            def dispatch(engine, item, params):
                seen.append(item.reference)
                if item.reference == "ref-129":
                    raise ValueError("fixture failure after first page")
                return [{"schema_id": "example", "target": item.reference, "kind": "measurement",
                         "coverage": {"examined": 1, "total": 1}, "fields": {"value": 7}}]
            with patch.object(device_manager, "device_lease", return_value=nullcontext()):
                result = module_supervisor.execute_registry(state, case, "Analyst", manifest,
                    "source", {}, {"method": "test"}, catalogue=catalogue,
                    entries=((f"ref-{i}", {"name": f"ref-{i}"}) for i in range(300)),
                    resolve=resolve, dispatch=dispatch)
            self.assertEqual(result["state"], "failed", result)
            self.assertEqual(len(seen), 130)
            with storage.database(state) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_results WHERE run_id=?",
                                                   (result["id"],)).fetchone()[0], 129)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM module_run_inputs WHERE run_id=?",
                                                   (result["id"],)).fetchone()[0], 300)
            run = module_store.start_registry_run(state, case, "Analyst", manifest, "source",
                {}, {"method": "test"}, [("one", {}), ("two", {})])
            with self.assertRaisesRegex(ValueError, "incomplete coverage"):
                module_store.finish_run(state, case, run, "Analyst", "completed")
            module_store.finish_run(state, case, run, "Analyst", "partial")
