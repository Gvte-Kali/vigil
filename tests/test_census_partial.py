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
                raw, mime = (root / name for name in ("raw", "mime"))
                path = b"/investigation/test/ok.txt"
                raw.write_bytes(b"\0".join((path, b"5", b"", b"", b"", b"", b"644", b"0", b"0", b"")) if readable else b"")
                (root / "mime-errors.log").touch()
                mime.write_bytes(path + b"\0text/plain; charset=us-ascii\0" if readable else b"")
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

    def test_inventory_preserves_linux_names_and_mime_association(self):
        names = ["unicode-é", "with\ttab", "with\nnewline", "invalid-\udcff"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = [root / "investigation" / "media" / name for name in names]
            paths[0].parent.mkdir(parents=True)
            for path in paths:
                path.write_bytes(b"synthetic text\n")
            summary = self.run_census(root)
            with sqlite3.connect(summary["db_path"]) as db:
                rows = db.execute("SELECT path_bytes, size, mime_type FROM files").fetchall()
                self.assertCountEqual(rows, [(os.fsencode(path), 15, "text/plain") for path in paths])
                self.assertEqual(db.execute("SELECT error_count FROM inventory_meta").fetchone(), (0,))
            query = subprocess.run(
                [sys.executable, str(SCRIPTS / "vigil_census_query.py"),
                 "--index", summary["db_path"], "--mime", "text/plain"],
                check=True, capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(query.stdout.splitlines()[0].split("\t")[0], str(paths[0]))
            self.assertIn("3 chemin(s)", query.stderr)

    def test_empty_inventory_publishes_zero_row_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            investigation = root / "investigation"
            (investigation / "empty").mkdir(parents=True)
            summary = self.run_census(root)
            index = Path(summary["db_path"])
            self.assertEqual(summary["db_sha256"], hashlib.sha256(index.read_bytes()).hexdigest())
            with sqlite3.connect(index) as db:
                self.assertEqual(db.execute(
                    "SELECT scan_status, total_files, error_count FROM inventory_meta"
                ).fetchone(), ("complete", 0, 0))
                self.assertEqual(db.execute("SELECT COUNT(*) FROM files").fetchone(), (0,))

    @staticmethod
    def run_census(root):
        tmp = str(root)
        investigation = root / "investigation"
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
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)
        return json.loads((root / "vigil_census.json").read_text())

    @staticmethod
    def write_index(root, *, find_status):
        writer = (SCRIPTS / "vigil_census.sh").read_text().split(
            "<<'PYCENSUS'\n", 1
        )[1].split("\nPYCENSUS\n", 1)[0]
        result = root / "result"
        mime_log = root / "mime-errors.log"
        subprocess.run(
            [sys.executable, "-", str(root / "raw"), str(root / "mime"),
             str(result), "date", "Alice", "Test",
             "Lab", str(root), "/investigation", "/stockage", "0", "0", "test",
             "", "0", str(SCRIPTS), "fixture", str(root / "find.log"),
             str(find_status), str(mime_log), "0"],
            input=writer, text=True, check=True, capture_output=True, timeout=10,
        )
        return json.loads(result.read_text())
