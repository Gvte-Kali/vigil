"""Exercise inventory keyset paging using actual SQLite binary keys."""
import sqlite3
import unittest

from vigil import module_inventory


class InventoryPagingTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE index_snapshots(case_id TEXT, source_id TEXT, id TEXT, status TEXT);
        CREATE TABLE index_snapshot_partitions(case_id TEXT, source_id TEXT, snapshot_id TEXT, partition_id TEXT);
        CREATE TABLE indexed_files(case_id TEXT, source_id TEXT, snapshot_id TEXT,
            partition_id TEXT, relative_path BLOB, size INTEGER,
            PRIMARY KEY(case_id,source_id,snapshot_id,partition_id,relative_path));
        """)
        self.key = ("a"*32, "b"*32, "c"*32)
        self.partitions = ("d"*32, "e"*32)
        self.db.execute("INSERT INTO index_snapshots VALUES (?,?,?,?)", (*self.key,"complete"))
        self.db.executemany("INSERT INTO index_snapshot_partitions VALUES (?,?,?,?)",
                            [(*self.key,p) for p in self.partitions])

    def insert(self, count):
        self.db.executemany("INSERT INTO indexed_files VALUES (?,?,?,?,?,?)",
                            ((*self.key,self.partitions[i%2],b"folder/"+i.to_bytes(4,"big").hex().encode(),i)
                             for i in range(count)))

    def test_ten_thousand_rows_are_ordered_and_bounded(self):
        self.insert(10000)
        expected = [tuple(row) for row in self.db.execute(
            "SELECT partition_id,relative_path,size FROM indexed_files ORDER BY partition_id,relative_path")]
        actual = []
        for page in module_inventory.pages(self.db,*self.key):
            self.assertLessEqual(len(page),128)
            actual.extend(tuple(row) for row in page)
        self.assertEqual(actual,expected)
        self.insert_extra()
        with self.assertRaisesRegex(ValueError,"maximum 10,000"):
            next(module_inventory.pages(self.db,*self.key))

    def insert_extra(self):
        self.db.execute("INSERT INTO indexed_files VALUES (?,?,?,?,?,?)",
                        (*self.key,self.partitions[0],b"extra",0))

    def test_scope_and_binary_prefix(self):
        self.insert(300)
        self.insert_extra()
        self.db.execute("INSERT INTO indexed_files VALUES (?,?,?,?,?,?)",
                        (*self.key,self.partitions[0],b"folder/\xff",1))
        self.db.execute("INSERT INTO indexed_files VALUES (?,?,?,?,?,?)",
                        (*self.key,self.partitions[0],b"folder2/other",0))
        rows = [r for page in module_inventory.pages(self.db,*self.key,partition=self.partitions[0],
                                                      prefix=b"folder") for r in page]
        self.assertEqual(len(rows),151)
        self.assertEqual(rows[-1]["relative_path"],b"folder/\xff")
        self.assertEqual(list(module_inventory.pages(self.db,*self.key,prefix=b"absent")),[])
        with self.assertRaisesRegex(ValueError,"outside"):
            list(module_inventory.pages(self.db,*self.key,partition="f"*32))
        with self.assertRaisesRegex(ValueError,"no usable"):
            list(module_inventory.pages(self.db,"f"*32,*self.key[1:]))
