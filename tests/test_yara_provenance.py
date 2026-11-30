import unittest
from vigil.yara_catalogue import SOURCES, namespace_origin


class ProvenanceTests(unittest.TestCase):
    def test_all_collections(self):
        digest = "a" * 64
        for key in SOURCES:
            with self.subTest(key=key):
                self.assertEqual(namespace_origin(key.replace("-", "_") + "_" + digest),
                                 {"collection": key, "source_sha256": digest})

    def test_native_and_custom(self):
        for key in ("vigil", "custom"):
            self.assertEqual(namespace_origin(key), {"collection": key, "source_sha256": None})

    def test_malformed_namespace(self):
        for namespace in ("community_fake", "elastic_" + "g" * 64, "unknown_" + "a" * 64):
            self.assertEqual(namespace_origin(namespace),
                             {"collection": "unknown", "source_sha256": None})


if __name__ == "__main__":
    unittest.main()
