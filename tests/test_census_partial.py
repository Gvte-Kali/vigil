import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts/analyse"


class PartialCensusTest(unittest.TestCase):
    def test_index_preserves_find_diagnostics_with_or_without_readable_files(self):
        for readable in (True, False):
            with self.subTest(readable=readable), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                find_log = root / "find.log"
                message = "find: '/investigation/test/broken': Input/output error"
                find_log.write_text(message + "\n", encoding="utf-8")
                raw, mime, encoding = (root / name for name in ("raw", "mime", "encoding"))
                raw.write_text("/investigation/test/ok.txt\t5\t\t\t\t\t644\t0\t0\n" if readable else "")
                mime_log = root / "mime-errors.log"
                mime_log.touch()
                mime.write_text("text/plain\n" if readable else "")
                encoding.write_text("us-ascii\n" if readable else "")
                summary = self.write_index(root, find_status=1)
                with sqlite3.connect(summary["db_path"]) as db:
                    self.assertEqual(db.execute(
                        "SELECT scan_status, error_count, find_exit_code FROM inventory_meta"
                    ).fetchone(), ("partial", 1, 1))
                    self.assertEqual(db.execute(
                        "SELECT stage, message FROM inventory_errors"
                    ).fetchall(), [("find", message)])
                    self.assertEqual(db.execute("SELECT path FROM files").fetchall(),
                                     [("/investigation/test/ok.txt",)] if readable else [])

    def test_legacy_tsv_does_not_round_trip_all_linux_names(self):
        names = ["unicode-é", "with\ttab", "with\nnewline", "invalid-\udcff"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in names:
                (root / name).write_bytes(b"fixture")
            output = subprocess.run(
                ["find", str(root), "-type", "f",
                 "-printf", "%p\\t%s\\t\\t\\t\\t\\t644\\t0\\t0\\n"],
                capture_output=True, check=True, timeout=10,
            ).stdout
            (root / "raw").write_bytes(output)
            (root / "mime").write_text("text/plain\n" * len(names))
            (root / "encoding").write_text("us-ascii\n" * len(names))
            (root / "find.log").touch()
            (root / "mime-errors.log").touch()

            summary = self.write_index(root, find_status=0)
            with sqlite3.connect(summary["db_path"]) as db:
                paths = {row[0] for row in db.execute("SELECT path FROM files")}
                self.assertIn(str(root / names[0]), paths)
                for name in names[1:]:
                    self.assertNotIn(str(root / name), paths)
                self.assertIn(str(root / "with"), paths)
                self.assertIn(str(root / "invalid-\ufffd"), paths)

    def test_empty_inventory_publishes_zero_row_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            investigation = root / "investigation"
            (investigation / "empty").mkdir(parents=True)
            commands = root / "bin"
            commands.mkdir()
            mountpoint = commands / "mountpoint"
            mountpoint.write_text("#!/bin/sh\nexit 0\n")
            mountpoint.chmod(0o700)
            env = dict(
                os.environ,
                PATH=f"{commands}:{Path(sys.executable).parent}:{os.environ['PATH']}",
                VIGIL_DATA_DIR=str(root / "data"),
                VIGIL_INVESTIGATION_DIR=str(investigation),
                VIGIL_STOCKAGE_DIR=str(root / "stockage"),
                VIGIL_CASE_CENSUS="0",
                TMPDIR=tmp,
            )
            # Standalone output is under VIGIL_BASE/hunt. Point that base at a
            # synthetic installation with only the required progress modules.
            installation = root / "vigil"
            installation.mkdir()
            (installation / "vigil").symlink_to(SCRIPTS.parents[1] / "vigil")
            env["VIGIL_BASE"] = str(installation)
            result = subprocess.run(
                ["bash", str(SCRIPTS / "vigil_census.sh"), "--no-project", "--no-pdf",
                 "--no-dedup", "--no-checksafe", "--user", "Analyst", "--json-out", tmp],
                env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            summary = json.loads((root / "vigil_census.json").read_text())
            index = Path(summary["db_path"])
            self.assertEqual(summary["db_sha256"], hashlib.sha256(index.read_bytes()).hexdigest())
            with sqlite3.connect(index) as db:
                self.assertEqual(db.execute(
                    "SELECT scan_status, total_files, error_count FROM inventory_meta"
                ).fetchone(), ("complete", 0, 0))
                self.assertEqual(db.execute("SELECT COUNT(*) FROM files").fetchone(), (0,))

    @staticmethod
    def write_index(root, *, find_status):
        writer = (SCRIPTS / "vigil_census.sh").read_text().split(
            "<<'PYCENSUS'\n", 1
        )[1].split("\nPYCENSUS\n", 1)[0]
        result = root / "result"
        mime_log = root / "mime-errors.log"
        subprocess.run(
            [sys.executable, "-", str(root / "raw"), str(root / "mime"),
             str(root / "encoding"), str(result), "date", "Alice", "Test",
             "Lab", str(root), "/investigation", "/stockage", "0", "0", "test",
             "", "0", str(SCRIPTS), "fixture", str(root / "find.log"),
             str(find_status), str(mime_log), "0", str(mime_log), "0"],
            input=writer, text=True, check=True, capture_output=True, timeout=10,
        )
        return json.loads(result.read_text())
