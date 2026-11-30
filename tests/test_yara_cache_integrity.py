import hashlib
import io
import unittest
from vigil.yara_manager import _verified_cache_bytes


class CacheIntegrityTests(unittest.TestCase):
    def test_valid_payload(self):
        payload = b"compiled test"
        self.assertEqual(_verified_cache_bytes(io.BytesIO(hashlib.sha256(payload).digest() + payload)), payload)

    def test_corrupted_payload(self):
        with self.assertRaises(ValueError):
            _verified_cache_bytes(io.BytesIO(hashlib.sha256(b"original").digest() + b"modified"))

    def test_truncated_header(self):
        with self.assertRaises(ValueError):
            _verified_cache_bytes(io.BytesIO(b"short"))


if __name__ == "__main__":
    unittest.main()
