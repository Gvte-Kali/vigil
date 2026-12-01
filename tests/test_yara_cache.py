import hashlib
import unittest
from unittest.mock import patch
import tempfile
from pathlib import Path
from vigil.yara_manager import _cached_compile

try:
    import yara
except ImportError:
    yara = None


@unittest.skipIf(yara is None, "yara-python unavailable")
class CacheTests(unittest.TestCase):
    def test_cache_roundtrip(self):
        sources = {"test": 'rule CacheTest { condition: true }'}
        fingerprint = hashlib.sha256(sources["test"].encode()).hexdigest()
        with tempfile.TemporaryDirectory() as root:
            with patch("vigil.yara_manager._cache_directory", return_value=Path(root)):
                first = _cached_compile(yara, sources, fingerprint, "standard")
                self.assertEqual(first.match(data=b"x")[0].rule, "CacheTest")
                with patch.object(yara, "compile", side_effect=AssertionError("cache miss")):
                    second = _cached_compile(yara, sources, fingerprint, "standard")
                self.assertEqual(second.match(data=b"x")[0].rule, "CacheTest")


if __name__ == "__main__":
    unittest.main()
