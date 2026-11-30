import unittest
from vigil.yara_manager import _deduplicate


class DeduplicationTests(unittest.TestCase):
    def test_external_duplicates(self):
        self.assertEqual(_deduplicate({"b": "same", "a": "same", "c": "other"}),
                         {"a": "same", "c": "other"})

    def test_native_and_custom_preserved(self):
        self.assertEqual(_deduplicate({"vigil": "same", "custom": "same", "external": "same"}),
                         {"vigil": "same", "custom": "same", "external": "same"})

    def test_deterministic_order(self):
        self.assertEqual(list(_deduplicate({"z": "same", "a": "same"})), ["a"])


if __name__ == "__main__":
    unittest.main()
