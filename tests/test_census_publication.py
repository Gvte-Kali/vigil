import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from typer.testing import CliRunner

from vigil import storage
from vigil.cli import app
from vigil.source_index import publish_census


class CensusPublicationTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name) / "cases.sqlite"
        with storage.database(self.state) as connection:
            self.case = storage.create_case(connection, "Case", "Analyst")
        self.mount = {
            "disk": "/dev/sda", "disk_sequence": "123", "major_minor": "8:1",
            "mountpoint": "/investigation/a", "capacity": 4096, "filesystem": "ext4",
        }
        self.recheck = Mock()

    def publish(self, mounts, files):
        publish_census(self.state, self.case, "Analyst", mounts, files,
                       "a" * 64, "complete", artifact="census_test.sqlite", recheck=self.recheck)

    def test_partitions_share_a_source_but_fresh_observations_stay_distinct(self):
        sibling = dict(self.mount, major_minor="8:2", mountpoint="/investigation/b")
        mounts = [self.mount, sibling]
        self.publish(mounts, [(b"/investigation/b/folder/\xff", 2, "text/plain")])
        self.publish([dict(self.mount, disk_sequence="124")], [])
        with storage.database(self.state) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM sources").fetchone()[0], 2)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM source_partitions").fetchone()[0], 3)
            row = connection.execute("SELECT relative_path, size FROM indexed_files").fetchone()
            self.assertEqual(tuple(row), (b"folder/\xff", 2))
            event = connection.execute("SELECT details FROM audit WHERE action = 'source.census'").fetchone()
            self.assertEqual(json.loads(event[0])["inventory_sha256"], "a" * 64)

    def test_mount_change_rolls_back_every_core_row(self):
        self.recheck.side_effect = ValueError("mount replaced")
        with self.assertRaisesRegex(ValueError, "mount replaced"):
            self.publish([self.mount], [(b"/investigation/a/file", 2, "text/plain")])
        with storage.database(self.state) as connection:
            for table in ("sources", "source_partitions", "index_snapshots",
                          "index_snapshot_partitions", "indexed_files"):
                self.assertEqual(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)

    def test_outside_path_and_duplicate_partition_refused(self):
        with self.assertRaisesRegex(ValueError, "no verified mount"):
            self.publish([self.mount], [(b"/investigation/ab/file", 2, "text/plain")])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.publish([self.mount, dict(self.mount, mountpoint="/investigation/b")], [])
        self.recheck.assert_not_called()

    def test_cli_reads_saved_index_offline_and_enforces_case_scope(self):
        self.publish([self.mount], [(b"/investigation/a/normal", 1, "text/plain"),
                                    (b"/investigation/a/raw-\xff", 2, "text/plain")])
        runner = CliRunner()
        options = ["--db", str(self.state)]
        result = runner.invoke(app, ["--json", "cases", "snapshots", self.case, *options])
        self.assertEqual(result.exit_code, 0, result.output)
        snapshot, = json.loads(result.output)
        command = ["--json", "cases", "index-files", self.case,
                   snapshot["source_id"], snapshot["snapshot_id"], *options]
        result = runner.invoke(app, [*command, "--offset", "1", "--limit", "1"])
        self.assertEqual(result.exit_code, 0, result.output)
        row, = json.loads(result.output)
        self.assertEqual(base64.b64decode(row["path_base64"]), b"raw-\xff")
        with storage.database(self.state) as connection:
            another_case = storage.create_case(connection, "Another Case", "Analyst")
        command[3] = another_case
        result = runner.invoke(app, command)
        self.assertEqual(result.exit_code, 1, result.output)
        self.assertIn("unknown index snapshot", result.output)
