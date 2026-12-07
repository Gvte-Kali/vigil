import hashlib
import struct
import tempfile
import unittest
from pathlib import Path

from vigil.images import inspect_raw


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
        import os
        from unittest.mock import patch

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
