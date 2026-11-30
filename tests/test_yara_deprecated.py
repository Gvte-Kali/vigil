import unittest
from unittest.mock import patch
from vigil.yara_catalogue import deprecated_path, sources


class DeprecatedTests(unittest.TestCase):
    def test_directories(self):
        for path in ("deprecated/Android/a.yar", "rules/Deprecated/a.yara"):
            self.assertTrue(deprecated_path(path))

    def test_filenames(self):
        for path in ("rules/a_deprecated.yar", "deprecated.yara", "a-DEPRECATED.yar"):
            self.assertTrue(deprecated_path(path))

    def test_active_paths(self):
        for path in ("rules/a.yar", "rules/notdeprecated.yar", "rules/deprecated_detection/a.yar"):
            self.assertFalse(deprecated_path(path))

    def test_existing_catalogue(self):
        meta = {"community": {"sources": {"a": "old", "b": "active"},
                              "source_paths": {"a": "deprecated/a.yar", "b": "rules/b.yar"}}}
        with patch("vigil.yara_catalogue.status", return_value=meta):
            self.assertEqual(sources("deep"), {"community_b": "active"})
            self.assertEqual(sources("standard"), {})
