import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vigil import storage


class SourceIndexMigrationTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "cases.sqlite"

    def create_v6(self):
        with sqlite3.connect(self.path) as connection:
            for statement in storage.SCHEMA_V6:
                connection.execute(statement)
            connection.execute(f"PRAGMA application_id = {storage.APPLICATION_ID}")
            connection.execute("PRAGMA user_version = 6")
            connection.execute("INSERT INTO operators VALUES ('a', 'Analyst')")
            connection.execute("INSERT INTO cases VALUES ('c', 'Case', NULL, NULL, 'date')")
            connection.execute(
                "INSERT INTO evidence VALUES ('e', 'c', '/fixture', 5, ?)", ("a" * 64,)
            )
            connection.execute(
                "INSERT INTO evidence_copies VALUES ('e', 'c', 'copies/e', 'source')"
            )
            connection.execute("INSERT INTO audit VALUES (1, 'date', 'a', 'c', 'action', '{}')")
            connection.execute("INSERT INTO case_archives VALUES ('c', ?, '{}')", ("b" * 64,))
            return {
                name: connection.execute(f"SELECT * FROM {name}").fetchall()
                for (name,) in connection.execute(
                    "SELECT name FROM sqlite_schema WHERE type = 'table'"
                )
            }

    def test_v6_keeps_every_legacy_table_and_row(self):
        original = self.create_v6()
        with storage.database(self.path) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 11)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            for table, rows in original.items():
                with self.subTest(table=table):
                    self.assertEqual(
                        [tuple(row) for row in connection.execute(f"SELECT * FROM {table}")],
                        rows,
                    )

    def test_upgrade_v7_preserves_saved_index_and_does_not_infer_a_live_binding(self):
        self.create_v6()
        with sqlite3.connect(self.path) as connection:
            for statement in storage.SOURCE_INDEX_DDL:
                connection.execute(statement)
            connection.execute("PRAGMA user_version = 7")
            connection.execute("INSERT INTO sources VALUES ('c', 's', 'block', 'date')")
            connection.execute("INSERT INTO index_snapshots VALUES ('c', 's', 'i', 2, 'complete', 'date', NULL)")
        with storage.database(self.path) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 11)
            self.assertEqual(connection.execute("SELECT id FROM index_snapshots").fetchone()[0], "i")
            self.assertEqual(connection.execute("SELECT count(*) FROM local_index_mounts").fetchone()[0], 0)

    def test_failed_migration_rolls_back_ddl_and_version(self):
        self.create_v6()
        with patch.object(storage, "SOURCE_INDEX_DDL", (storage.SOURCE_INDEX_DDL[0], "INVALID")):
            with self.assertRaises(sqlite3.OperationalError):
                with storage.database(self.path):
                    self.fail("failed migration yielded a connection")
        with sqlite3.connect(self.path) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 6)
            self.assertIsNone(connection.execute(
                "SELECT name FROM sqlite_schema WHERE name = 'sources'"
            ).fetchone())

    def test_partition_scope_and_byte_paths(self):
        self.create_v6()
        with storage.database(self.path) as connection:
            connection.execute("INSERT INTO cases VALUES ('other', 'Other', NULL, NULL, 'date')")
            connection.executemany(
                "INSERT INTO sources VALUES (?, ?, 'block', 'date')",
                [("c", "s1"), ("c", "s2"), ("other", "s1")],
            )
            connection.executemany(
                """INSERT INTO source_partitions (case_id, source_id, id)
                   VALUES (?, ?, ?)""",
                [("c", "s1", "p"), ("c", "s2", "wrong-source"), ("other", "s1", "wrong-case")],
            )
            connection.execute(
                "INSERT INTO index_snapshots VALUES ('c', 's1', 'i', 1, 'partial', 'date', NULL)"
            )
            connection.execute("INSERT INTO index_snapshot_partitions VALUES ('c', 's1', 'i', 'p')")
            for partition in ("wrong-source", "wrong-case"):
                with self.subTest(partition=partition), self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(
                        "INSERT INTO index_snapshot_partitions VALUES ('c', 's1', 'i', ?)",
                        (partition,),
                    )
            insert_file = "INSERT INTO indexed_files VALUES ('c', 's1', 'i', 'p', ?, 5, NULL)"
            paths = [b"a\tb", b"a\nb", "é".encode(), b"folder/\xff"]
            connection.executemany(insert_file, [(path,) for path in paths])
            self.assertCountEqual(
                [row[0] for row in connection.execute("SELECT relative_path FROM indexed_files")],
                paths,
            )
            for invalid in ("text", b"", b"/absolute", b"a/../b", b"a/./b", b"a//b", b"a/", b"a\x00b"):
                with self.subTest(invalid=invalid), self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(insert_file, (invalid,))
