import hashlib
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner

from vigil import storage
from vigil.cli import app

from vigil.images import inspect_case_raw, inspect_raw


class RawImageTest(unittest.TestCase):
    def test_inspects_synthetic_mbr_and_preserves_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "image.raw"
            data = bytearray(2048)
            data[510:512] = b"\x55\xaa"
            data[450] = 0x83
            struct.pack_into("<II", data, 454, 1, 2)
            path.write_bytes(data)
            result = inspect_raw(path)
            self.assertEqual(
                result["partitions"],
                [{"number": 1, "type": "0x83", "offset": 512, "size": 1024}],
            )
            self.assertEqual(result["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(path.read_bytes(), data)
            struct.pack_into("<II", data, 454, 1, 8)
            path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "runs past"):
                inspect_raw(path)
            data[450] = 0xEE
            path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "GPT"):
                inspect_raw(path)

    def test_out_of_order_adjacent_partitions_and_overlapping_partitions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "image.raw"
            data = bytearray(4096 * 5)
            data[510:512] = b"\x55\xaa"
            for offset, start, size in ((446, 3, 2), (462, 1, 2)):
                data[offset + 4] = 0x83
                struct.pack_into("<II", data, offset + 8, start, size)
            path.write_bytes(data)
            result = inspect_raw(path, 4096)
            self.assertEqual([row["offset"] for row in result["partitions"]], [12288, 4096])
            struct.pack_into("<I", data, 462 + 12, 3)
            path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "overlapping MBR partitions 2 and 1"):
                inspect_raw(path, 4096)
            self.assertEqual(path.read_bytes(), data)

    def test_rejects_replaced_image_during_hash_and_final_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, replacement, alias = (Path(tmp) / name for name in ("source", "replacement", "alias"))
            path.write_bytes(bytes(1024))
            replacement.write_bytes(bytes(1024))
            alias.symlink_to(path)
            with self.assertRaises(OSError):
                inspect_raw(alias)

            def swap(stream, algorithm):
                os.replace(replacement, path)
                return original_digest(stream, algorithm)

            original_digest = hashlib.file_digest
            with patch("vigil.images.hashlib.file_digest", side_effect=swap):
                with self.assertRaisesRegex(ValueError, "image changed"):
                    inspect_raw(path)

    def test_cli_records_only_successful_case_inspection(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "épreuve brute.img"
            data = bytes(1024)
            image.write_bytes(data)
            db = Path(tmp) / "cases.sqlite"
            with storage.database(db) as connection:
                case_id = storage.create_case(connection, "Fixture", "Alice")
                deleted_id = storage.create_case(connection, "Deleted fixture", "Alice")
                storage.delete_case(connection, deleted_id, "Alice")
            runner = CliRunner()
            args = ["--json", "evidence", "inspect-raw", str(image), "--db", str(db)]
            adhoc = runner.invoke(app, args)
            self.assertEqual(adhoc.exit_code, 0, adhoc.output)
            for options in (
                ["--case-id", case_id],
                ["--case-id", case_id, "--operator", " "],
                ["--case-id", "missing", "--operator", "Alice"],
                ["--case-id", deleted_id, "--operator", "Alice"],
                ["--case-id", case_id, "--operator", "Alice", "--sector-size", "256"],
            ):
                with self.subTest(options=options):
                    self.assertNotEqual(runner.invoke(app, args + options).exit_code, 0)
            result = runner.invoke(app, args + ["--case-id", case_id, "--operator", "Alice"])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertEqual(json.loads(result.output), json.loads(adhoc.output))
            with storage.database(db) as connection:
                entries = connection.execute("""
                    SELECT case_id, name, details FROM audit JOIN operators ON operator_id = operators.id
                    WHERE action = 'evidence.inspect-raw'
                """).fetchall()
            self.assertEqual(len(entries), 1)
            entry = entries[0]
            self.assertEqual((entry["case_id"], entry["name"]), (case_id, "Alice"))
            self.assertEqual(json.loads(entry["details"]), {"path": str(image), **inspect_raw(image)})
            self.assertEqual(image.read_bytes(), data)

    def test_refuses_case_database_as_input_even_via_hard_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "cases.sqlite"
            with storage.database(db) as connection:
                case_id = storage.create_case(connection, "Fixture", "Alice")
            image = Path(tmp) / "alias.raw"
            os.link(db, image)
            original = db.read_bytes()
            with patch("vigil.images.database") as connect:
                with self.assertRaisesRegex(ValueError, "separate from the case database"):
                    inspect_case_raw(db, case_id, "Alice", image)
                connect.assert_not_called()
            self.assertEqual(db.read_bytes(), original)
