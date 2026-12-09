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
            self.assertEqual(copy_database(path, restored, restore=True)["schema_version"], 9)
            with sqlite3.connect(path) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 8)
            self.assertEqual(workflow_presets.list_global_presets(restored), [
                {"id": "fixture", "revision": 1, "preset": preset},
            ])
            self.assertEqual(workflow_presets.list_global_presets(path), [
                {"id": "fixture", "revision": 1, "preset": preset},
            ])
            with sqlite3.connect(path) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 9)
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
                self.assertEqual(copy_database(backup, restored, restore=True)["schema_version"], 9)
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
