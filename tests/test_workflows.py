import base64
import json
import os
import tempfile
import unittest
from contextlib import contextmanager, nullcontext
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner

from vigil import source_index, storage, workflows
from vigil.case_export import export_case
from vigil.case_import import import_archive
from vigil.cli import app


class EntropyWorkflowTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.state = self.root / "cases.sqlite"
        with storage.database(self.state) as connection:
            self.case = storage.create_case(connection, "Fixture", "Analyst")
            self.other = storage.create_case(connection, "Other", "Analyst")
        self.base = Path("/investigation/workflow-fixture")
        self.mount = {
            "mountpoint": str(self.base), "mount_id": 321, "unique_mount_id": 987654, "major_minor": "8:1",
            "disk_sequence": "123", "path": "/dev/sda1", "disk": "/dev/sda",
            "capacity": 4096, "filesystem": "ext4", "mount_mode": "ro",
            "block_mode": "ro", "disk_mode": "ro", "verified": True,
        }
        folder = self.root / "folder"
        folder.mkdir()
        (folder / "uniform").write_bytes(bytes(range(256)) * 2)
        (folder / "constant").write_bytes(b"X" * 512)
        (folder / "empty").touch()
        files = [(os.fsencode(self.base / "folder" / path.name), path.stat().st_size, "")
                 for path in folder.iterdir()]
        source_index.publish_census(self.state, self.case, "Analyst", [self.mount], files,
                                    "a" * 64, "complete", artifact="fixture.sqlite", recheck=lambda mounts: None)
        snapshot, = source_index.list_snapshots(self.state, self.case)
        self.key = self.case, snapshot["source_id"], snapshot["snapshot_id"]
        self.cli = CliRunner()
        unique = patch.object(workflows.inspection, "unique_mount_id", return_value=self.mount["unique_mount_id"])
        unique.start()
        self.addCleanup(unique.stop)

    @contextmanager
    def open_fixture(self, path, root, mount_id):
        self.assertEqual(root, self.base)
        self.assertEqual(mount_id, self.mount["mount_id"])
        with (self.root / path.relative_to(root)).open("rb") as stream:
            yield stream.fileno()

    def run_cli(self, *args, status=0, state=None):
        result = self.cli.invoke(app, ["--json", "analysis", *args, "--db", str(state or self.state)])
        self.assertEqual(result.exit_code, status, result.output)
        return json.loads(result.stdout)

    def test_entropy_qualification_pdf_and_archive_roundtrip(self):
        with patch.object(workflows.device_manager, "device_lease", return_value=nullcontext()),              patch.object(workflows.device_manager, "status", return_value=[self.mount]),              patch.object(workflows.inspection, "open_evidence_path", side_effect=self.open_fixture):
            run = self.run_cli("entropy", *self.key, "--operator", "Analyst",
                               "--directory", "folder", "--sample-bytes", "256")
        self.assertEqual(run["status"], "completed")
        results = {row["path"]: row for row in run["findings"]}
        self.assertEqual((results["folder/uniform"]["value"], results["folder/uniform"]["bytes_read"]), (8, 256))
        self.assertEqual(results["folder/constant"]["value"], 0)
        self.assertEqual(results["folder/empty"]["state"], "empty")
        identifier = run["id"]
        evidence = storage.register_file(self.state, self.case, self.root / "folder" / "constant", "Analyst")
        self.run_cli("qualify-run", self.case, identifier, "Synthetic fixture",
                     "--operator", "Reviewer", "--evidence-id", evidence["id"])
        report = self.run_cli("report-run", self.case, identifier, str(self.root))
        self.assertTrue(Path(report["pdf"]).read_bytes().startswith(b"%PDF-"))
        with self.assertRaisesRegex(ValueError, "unknown workflow run"):
            workflows.show_run(self.state, self.other, identifier)
        archive = export_case(self.state, self.case, "Analyst", self.root)
        restored_state = self.state
        restored = import_archive(restored_state, archive.archive, "Reviewer")
        self.assertEqual(restored["schema_version"], 5)
        restored_case = restored["case_id"]
        result = self.run_cli("show-run", restored_case, identifier, state=restored_state)
        self.assertEqual(result["findings"], run["findings"])
        qualification, = result["qualifications"]
        self.assertEqual(qualification["assessment"], "Synthetic fixture")
        self.assertNotEqual(qualification["evidence_id"], evidence["id"])
        with storage.database(restored_state) as connection:
            owner = connection.execute("SELECT case_id FROM evidence WHERE id = ?",
                                       (qualification["evidence_id"],)).fetchone()
            self.assertEqual(owner[0], restored_case)
        with patch.object(workflows.device_manager, "device_lease", return_value=nullcontext()),              patch.object(workflows.inspection, "open_evidence_path") as inaccessible:
            blocked = self.run_cli("entropy", restored_case, *self.key[1:],
                                   "--operator", "Reviewer", state=restored_state, status=1)
        inaccessible.assert_not_called()
        self.assertEqual(blocked["status"], "blocked")

    def test_cancelled_run_retains_completed_findings(self):
        def cancel(done, total):
            self.assertEqual((done, total), (1, 3))
            raise KeyboardInterrupt

        with patch.object(workflows.device_manager, "device_lease", return_value=nullcontext()),              patch.object(workflows.device_manager, "status", return_value=[self.mount]),              patch.object(workflows.inspection, "open_evidence_path", side_effect=self.open_fixture):
            run = workflows.run_entropy(self.state, *self.key, "Analyst", progress=cancel)
        self.assertEqual(run["status"], "cancelled")
        self.assertEqual(len(run["findings"]), 1)

    def test_replaced_read_only_mount_is_never_opened(self):
        changed = dict(self.mount, disk_sequence="124")
        with patch.object(workflows.device_manager, "device_lease", return_value=nullcontext()),              patch.object(workflows.device_manager, "status", return_value=[changed]),              patch.object(workflows.inspection, "open_evidence_path") as opener:
            run = workflows.run_entropy(self.state, *self.key, "Analyst")
        self.assertEqual(run["status"], "partial")
        self.assertTrue(all(row["state"] == "inaccessible" for row in run["findings"]))
        opener.assert_not_called()

    def test_reused_legacy_mount_identifier_is_rejected(self):
        with patch.object(workflows.device_manager, "device_lease", return_value=nullcontext()), \
             patch.object(workflows.device_manager, "status", return_value=[self.mount]), \
             patch.object(workflows.inspection, "open_evidence_path", side_effect=self.open_fixture), \
             patch.object(workflows.inspection, "unique_mount_id", return_value=444):
            run = workflows.run_entropy(self.state, *self.key, "Analyst")
        self.assertEqual(run["status"], "partial")
        self.assertTrue(all(row["bytes_read"] == 0 for row in run["findings"]))

    def test_recover_dead_worker_before_deletion(self):
        with storage.database(self.state) as connection:
            connection.execute(
                """INSERT INTO workflow_runs VALUES (?, 'abandoned', ?, ?, 'entropy.shannon',
                   1, 'Analyst', ?, NULL, 'running', 3, '{}', NULL)""", (*self.key, storage.utc_now()),
            )
            with self.assertRaisesRegex(ValueError, "unfinished"):
                storage.delete_case(connection, self.case, "Analyst")
        with patch.object(workflows.device_manager, "device_lease", return_value=nullcontext()) as lease:
            self.run_cli("recover-run", self.case, "abandoned", "--operator", "Analyst")
        lease.assert_called_once_with()
        self.assertEqual(workflows.show_run(self.state, self.case, "abandoned")["status"], "failed")

    def test_exact_full_file_scope_and_changed_size(self):
        path = base64.b64encode(b"folder/uniform").decode("ascii")
        with patch.object(workflows.device_manager, "device_lease", return_value=nullcontext()), \
             patch.object(workflows.device_manager, "status", return_value=[self.mount]), \
             patch.object(workflows.inspection, "open_evidence_path", side_effect=self.open_fixture):
            run = self.run_cli("entropy", *self.key, "--operator", "Analyst",
                               "--path-base64", path, "--sample-bytes", "0")
            finding, = run["findings"]
            self.assertEqual(finding["bytes_read"], 512)
            empty = base64.b64encode(b"folder/empty").decode("ascii")
            multiple = self.run_cli("entropy", *self.key, "--operator", "Analyst",
                                    "--path-base64", path, "--path-base64", empty)
            self.assertEqual(multiple["planned"], 2)
            (self.root / "folder" / "uniform").write_bytes(b"changed")
            changed = self.run_cli("entropy", *self.key, "--operator", "Analyst",
                                   "--path-base64", path, status=3)
        finding, = changed["findings"]
        self.assertEqual((finding["state"], finding["value"], finding["bytes_read"]), ("changed", None, 0))

    def test_evidence_entropy_uses_verified_copy_and_roundtrips(self):
        original = self.root / "folder" / "uniform"
        record = storage.register_file(self.state, self.case, original, "Analyst")
        original.unlink()
        with patch.object(workflows.device_manager, "device_lease", return_value=nullcontext()), \
             patch.object(workflows.device_manager, "status", side_effect=AssertionError("mount access")):
            run = self.run_cli("entropy-evidence", self.case, record["id"], "--operator", "Analyst",
                               "--sample-bytes", "256")
        finding, = run["findings"]
        self.assertEqual((finding["value"], finding["bytes_read"]), (8, 256))
        self.assertEqual(finding["evidence_sha256"], record["sha256"])
        archive = export_case(self.state, self.case, "Analyst", self.root)
        restored = import_archive(self.state, archive.archive, "Reviewer")
        imported = workflows.show_run(self.state, restored["case_id"], run["id"])
        self.assertEqual(imported["findings"], run["findings"])

    def test_evidence_entropy_rejects_tampering_outside_sample_and_missing_copy(self):
        original = self.root / "folder" / "uniform"
        record = storage.register_file(self.state, self.case, original, "Analyst")
        copy = storage.evidence_copy_path(self.state, self.case, record["id"])
        copy.chmod(0o600)
        copy.write_bytes(original.read_bytes()[:-1] + b"\0")
        copy.chmod(0o400)
        with patch.object(workflows.device_manager, "device_lease", return_value=nullcontext()):
            changed = self.run_cli("entropy-evidence", self.case, record["id"], "--operator",
                                   "Analyst", "--sample-bytes", "1", status=3)
            copy.unlink()
            missing = self.run_cli("entropy-evidence", self.case, record["id"], "--operator",
                                   "Analyst", status=3)
            with self.assertRaisesRegex(ValueError, "another case"):
                workflows.run_evidence_entropy(self.state, self.other, [record["id"]], "Analyst")
        self.assertEqual(changed["findings"][0]["state"], "changed")
        self.assertIsNone(changed["findings"][0]["value"])
        self.assertEqual(missing["findings"][0]["state"], "inaccessible")
        self.assertTrue(original.is_file())

    def test_preset_revision_order_and_archive(self):
        from vigil import workflow_presets

        document = {"version": 1, "name": "Two passes", "directory": "folder", "steps": [
            {"engine": "entropy.shannon", "sample_bytes": 4},
            {"engine": "entropy.shannon", "sample_bytes": 256},
        ]}
        path = self.root / "preset.json"
        path.write_text(json.dumps(document))
        first = self.run_cli("import-preset", self.case, str(path), "--operator", "Analyst")
        self.assertEqual(self.run_cli("export-preset", self.case, first["id"], "1"), document)
        document["steps"].reverse()
        second = workflow_presets.save_preset(self.state, self.case, "Analyst", json.dumps(document),
                                              identifier=first["id"], revision=1)
        self.assertEqual(second["revision"], 2)
        self.assertEqual(self.run_cli("presets", self.case, "--all-revisions"), [first, second])
        with self.assertRaisesRegex(ValueError, "revision"):
            workflow_presets.save_preset(self.state, self.case, "Analyst", json.dumps(document),
                                         identifier=first["id"], revision=1)
        with patch.object(workflows.device_manager, "device_lease", return_value=nullcontext()), \
             patch.object(workflows.device_manager, "status", return_value=[self.mount]), \
             patch.object(workflows.inspection, "open_evidence_path", side_effect=self.open_fixture):
            plan = self.run_cli("run-preset", self.case, first["id"], "2", *self.key[1:],
                                "--operator", "Analyst")
        self.assertEqual(plan["status"], "completed")
        results = [workflows.show_run(self.state, self.case, step["run_id"]) for step in plan["steps"]]
        self.assertEqual([run["parameters"]["sample_bytes"] for run in results], [256, 4])
        archive = export_case(self.state, self.case, "Analyst", self.root)
        restored = import_archive(self.state, archive.archive, "Reviewer")
        self.assertEqual(workflow_presets.list_presets(self.state, restored["case_id"]), [second])
        self.assertEqual([row["size"] for row in source_index.list_indexed_files(
            self.state, *self.key, min_size=512, max_size=512,
        )], [512, 512])

    def test_presets_reject_unavailable_engines(self):
        from vigil import workflow_presets

        with self.assertRaisesRegex(ValueError, "engine unavailable"):
            workflow_presets.parse_preset(json.dumps({
                "version": 1, "name": "Unsupported", "directory": None,
                "steps": [{"engine": "other", "sample_bytes": 1}],
            }))

    def test_offline_case_and_evidence_reports_after_reimport(self):
        from pypdf import PdfReader

        original = self.root / "folder" / "uniform"
        record = storage.register_file(self.state, self.case, original, "Analyst")
        unrelated = storage.register_file(self.state, self.case, self.root / "folder" / "constant", "Analyst")
        with patch.object(workflows.device_manager, "device_lease", return_value=nullcontext()):
            run = workflows.run_evidence_entropy(self.state, self.case, [record["id"]], "Analyst")
        archive = export_case(self.state, self.case, "Analyst", self.root)
        restored = import_archive(self.state, archive.archive, "Reviewer")
        case = restored["case_id"]
        with storage.database(self.state) as connection:
            restored_id = connection.execute(
                "SELECT id FROM evidence WHERE case_id = ? AND sha256 = ?", (case, record["sha256"]),
            ).fetchone()[0]
        for extra in ([], ["--evidence-id", restored_id]):
            result = self.cli.invoke(app, ["--json", "reports", "case-pdf", case, str(self.root),
                                           "--db", str(self.state), *extra])
            self.assertEqual(result.exit_code, 0, result.output)
            text = "".join("".join(page.extract_text().split()) for page in
                           PdfReader(json.loads(result.stdout)["pdf"]).pages)
            self.assertIn(record["sha256"], text)
            self.assertIn(run["id"], text)
            self.assertEqual(unrelated["sha256"] in text, not extra)

    def test_timeline_and_hash_matching_remain_case_scoped(self):
        record = storage.register_file(self.state, self.case, self.root / "folder" / "uniform", "Analyst")
        with storage.database(self.state) as connection:
            storage.audit(connection, "Analyst", self.case, "fixture.earlier", {})
            connection.execute("UPDATE audit SET timestamp = ? WHERE action = 'fixture.earlier'",
                               ("2024-01-01T04:30:00+05:00",))
        result = self.cli.invoke(app, ["--json", "cases", "timeline", self.case, "--db", str(self.state)])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(json.loads(result.stdout)[0]["action"], "fixture.earlier")
        for case, expected in ((self.case, 1), (self.other, 0)):
            result = self.cli.invoke(app, ["--json", "cases", "match-sha256", case, record["sha256"].upper(),
                                           "--db", str(self.state)])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertEqual(len(json.loads(result.stdout)["matches"]), expected)


    def test_global_workflow_freezes_revision_and_consolidates_steps(self):
        from vigil import workflow_presets
        from pypdf import PdfReader

        document = {"version": 1, "name": "Reusable", "directory": "folder", "steps": [
            {"engine": "entropy.shannon", "sample_bytes": 4},
            {"engine": "entropy.shannon", "sample_bytes": 256},
        ]}
        first = workflow_presets.save_global_preset(self.state, "Analyst", json.dumps(document))
        self.assertEqual(workflow_presets.list_presets(self.state, self.case), [])
        with patch.object(workflows.device_manager, "device_lease", return_value=nullcontext()), \
             patch.object(workflows.device_manager, "status", return_value=[self.mount]), \
             patch.object(workflows.inspection, "open_evidence_path", side_effect=self.open_fixture):
            plan = self.run_cli("run-preset", self.case, first["id"], "1", *self.key[1:],
                                "--operator", "Analyst", "--global-preset", "--consolidated")
        self.assertEqual(plan["status"], "completed")
        self.assertEqual(len(plan["steps"]), 2)
        pdf = Path(plan["report"])
        self.assertTrue(pdf.is_file())
        text = " ".join(page.extract_text() for page in PdfReader(pdf).pages)
        for step in plan["steps"]:
            self.assertIn(step["run_id"], text)
        self.assertEqual(workflow_presets.list_presets(self.state, self.case), [first])
        document["name"] = "Updated"
        second = workflow_presets.save_global_preset(self.state, "Analyst", json.dumps(document),
                                                       identifier=first["id"], revision=1)
        self.assertEqual(second["revision"], 2)
        self.assertEqual(workflow_presets.list_presets(self.state, self.case), [first])
        self.assertEqual(workflow_presets.list_presets(self.state, self.other), [])
        self.assertEqual(workflow_presets.attach_global_preset(self.state, self.other, "Analyst",
                                                              first["id"], 2), second)

    def test_current_selection_preserves_complete_runs_and_source_scope(self):
        from vigil.workflow_selection import case_selection

        with patch.object(workflows.device_manager, "device_lease", return_value=nullcontext()), \
             patch.object(workflows.device_manager, "status", return_value=[self.mount]), \
             patch.object(workflows.inspection, "open_evidence_path", side_effect=self.open_fixture):
            complete = workflows.run_entropy(self.state, *self.key, "Analyst")
            profile = workflows.run_entropy(self.state, *self.key, "Analyst", sample_bytes=64)
            overlap = workflows.run_entropy(self.state, *self.key, "Analyst", prefix=b"folder")
        with patch.object(workflows.device_manager, "device_lease", return_value=nullcontext()), \
             patch.object(workflows.device_manager, "status", return_value=[]):
            partial = workflows.run_entropy(self.state, *self.key, "Analyst")
        with storage.database(self.state) as connection:
            rows = {row["id"]: row for row in case_selection(connection, self.case)}
            self.assertEqual(len(rows), 3)
        self.assertEqual(set(rows), {complete["id"], profile["id"], overlap["id"]})
        self.assertEqual(rows[complete["id"]]["newer_attempt"]["id"], partial["id"])
        self.assertIn("mount has changed", rows[complete["id"]]["newer_attempt"]["diagnostic"])
        self.assertEqual(len(workflows.list_runs(self.state, self.case)), 4)

    def test_selection_uses_utc_ties_and_keeps_distinct_or_unknown_sources(self):
        from vigil.workflow_selection import select

        params = dict(sample_bytes=0, partition=None, prefix_base64=None, paths_base64=["Yg==", "YQ=="],
                      inventory_status="complete")
        first = {
            "id": "a", "engine": "entropy.shannon", "engine_version": 1, "source_id": "source-1",
            "source_kind": "block", "snapshot_id": "snapshot", "inventory_sha256": "a" * 64,
            "status": "completed", "diagnostic": None, "has_findings": True,
            "ended_at": "2026-12-09T14:00:00+02:00", "parameters": json.dumps(params),
        }
        tie = dict(first, id="b", ended_at="2026-12-09T12:00:00+00:00",
                   parameters=json.dumps(dict(params, paths_base64=["YQ==", "Yg=="])))
        distinct = dict(first, id="c", source_id="source-2")
        ambiguous = dict(first, id="d", inventory_sha256=None)
        self.assertEqual({row["id"] for row in select([first, tie, distinct, ambiguous])}, {"b", "c", "d"})
        partial = dict(first, id="e", status="partial")
        failed = dict(first, id="f", status="failed", has_findings=False, diagnostic="read error")
        chosen, = select([partial, failed])
        self.assertEqual(chosen["id"], "e")
        self.assertEqual(chosen["newer_attempt"]["diagnostic"], "read error")


    def test_generic_indexed_input_requires_live_binding_and_readonly_descriptor(self):
        from types import SimpleNamespace
        from vigil import module_inputs

        with storage.database(self.state) as connection:
            partition = connection.execute(
                "SELECT partition_id FROM index_snapshot_partitions WHERE case_id=? AND source_id=? AND snapshot_id=?",
                self.key).fetchone()[0]
        args = (*self.key, partition, b"folder/uniform")
        with patch.object(workflows.device_manager, "device_lease", return_value=nullcontext()), \
             patch.object(workflows.device_manager, "status", return_value=[self.mount]), \
             patch.object(workflows.inspection, "open_evidence_path", side_effect=self.open_fixture), \
             patch.object(module_inputs.os, "fstatvfs", return_value=SimpleNamespace(f_flag=os.ST_RDONLY)):
            with module_inputs.open_indexed_input(self.state, *args) as item:
                self.assertEqual(os.read(item.descriptor, 256), bytes(range(256)))
                with self.assertRaises(OSError):
                    os.write(item.descriptor, b"x")
                token = item.identity
            with module_inputs.open_indexed_input(self.state, *args) as again:
                self.assertEqual(again.identity, token)
            with self.assertRaisesRegex(ValueError, "no verified local"):
                with module_inputs.open_indexed_input(self.state, self.other, *args[1:]):
                    self.fail("foreign input opened")
            with self.assertRaisesRegex(ValueError, "invalid relative"):
                with module_inputs.open_indexed_input(self.state, *args[:-1], b"../secret"):
                    self.fail("traversal opened")
            with patch.object(workflows.inspection, "unique_mount_id", return_value=444):
                with self.assertRaisesRegex(ValueError, "mount instance changed"):
                    with module_inputs.open_indexed_input(self.state, *args):
                        self.fail("changed mount opened")
            with patch.object(module_inputs.os, "fstatvfs", return_value=SimpleNamespace(f_flag=0)):
                with self.assertRaisesRegex(ValueError, "read-only mount"):
                    with module_inputs.open_indexed_input(self.state, *args):
                        self.fail("writable input opened")
            exported = export_case(self.state, self.case, "Analyst", self.root)
            imported = import_archive(self.state, exported.archive, "Reviewer")
            with self.assertRaisesRegex(ValueError, "no verified local"):
                with module_inputs.open_indexed_input(self.state, imported["case_id"], *args[1:]):
                    self.fail("archived inventory authorized a live read")

    def test_generic_evidence_copy_verifies_hash_before_and_after_read(self):
        from vigil import module_inputs

        original = self.root / "folder" / "uniform"
        record = storage.register_file(self.state, self.case, original, "Analyst")
        path = storage.evidence_copy_path(self.state, self.case, record["id"])
        with patch.object(workflows.device_manager, "device_lease", return_value=nullcontext()):
            with module_inputs.open_copy_input(self.state, self.case, record["id"], max_bytes=512) as item:
                self.assertEqual(os.read(item.descriptor, 512), bytes(range(256)) * 2)
                with self.assertRaises(OSError):
                    os.write(item.descriptor, b"x")
            with self.assertRaisesRegex(ValueError, "budget"):
                with module_inputs.open_copy_input(self.state, self.case, record["id"], max_bytes=511):
                    self.fail("oversized input opened")
            with self.assertRaisesRegex(ValueError, "unknown evidence"):
                with module_inputs.open_copy_input(self.state, self.other, record["id"], max_bytes=512):
                    self.fail("foreign evidence opened")
            with self.assertRaisesRegex(ValueError, "integrity"):
                with module_inputs.open_copy_input(self.state, self.case, record["id"], max_bytes=512):
                    path.chmod(0o600)
                    path.write_bytes(b"X" * 512)
                    path.chmod(0o400)
            with self.assertRaisesRegex(ValueError, "integrity"):
                with module_inputs.open_copy_input(self.state, self.case, record["id"], max_bytes=512):
                    self.fail("tampered copy opened")
