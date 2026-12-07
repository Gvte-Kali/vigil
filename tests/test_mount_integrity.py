import importlib
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts/analyse"
with patch("sys.path", [str(SCRIPTS), *sys.path]):
    integrity = importlib.import_module("vigil_mount_integrity")


class MountIntegrityTest(unittest.TestCase):
    def test_tree_digest_uses_relative_paths_and_content(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(integrity, "require_mount"):
            root = Path(tmp)
            (root / "one").mkdir()
            (root / "two").mkdir()
            for folder in ("one", "two"):
                (root / folder / "regular").write_bytes(b"same")
                (root / folder / "ignored").symlink_to("/nonexistent")
            before = integrity.tree_digest(root / "one", "42")
            events = []
            with_progress = integrity.tree_digest(
                root / "one", "42", progress=lambda files, done, total, current:
                events.append((files, done, total, current)))
            self.assertEqual(before, with_progress)
            self.assertTrue(events)
            self.assertEqual(events[-1][1:3], (4, 4))
            self.assertEqual(before, integrity.tree_digest(root / "two", "43"))
            self.assertEqual(before[1], 1)
            (root / "two" / "regular").write_bytes(b"else")
            self.assertNotEqual(before, integrity.tree_digest(root / "two", "43"))

    def test_reference_is_per_mount_and_read_failure_is_inconclusive(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            root = Path(tmp)
            one, two = "/investigation/sdb/sdb1", "/investigation/sdb/sdb2"
            with patch.object(integrity, "mount_identity", side_effect=lambda path: ["boot", path]), \
                    patch.object(integrity, "tree_digest", side_effect=[("a", 1), ("b", 1), ("a", 1), ("changed", 1)]):
                integrity.check("begin-full", one, root)
                self.assertEqual(integrity.check("record", one, root), 0)
                integrity.check("begin-full", two, root)
                self.assertEqual(integrity.check("record", two, root), 0)
                self.assertEqual(integrity.check("verify", one, root), 0)
                self.assertEqual(integrity.check("verify", two, root), 2)
                self.assertEqual(len(list(root.glob("integrity-*.json"))), 2)
            with patch.object(integrity, "mount_identity", return_value=["boot", one]), \
                    patch.object(integrity, "tree_digest", side_effect=OSError("fixture I/O error")):
                with self.assertRaisesRegex(OSError, "fixture I/O"):
                    integrity.check("verify", one, root)

    def test_status_without_reference_does_not_read_content(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()) as output, \
                patch.object(integrity, "mount_identity", return_value=["boot", "mount"]), \
                patch.object(integrity, "tree_digest") as digest:
            self.assertEqual(integrity.check("status", "/investigation/test", Path(tmp)), 0)
            digest.assert_not_called()
            self.assertIn("not_recorded", output.getvalue())

    def test_reference_state_transitions_and_failed_replacement_preserves_old_reference(self):
        import json
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()) as output:
            root = Path(tmp)
            target = "/investigation/test"
            identity = ["boot", "mount"]
            def status():
                output.seek(0)
                output.truncate()
                integrity.check("status", target, root)
                return json.loads(output.getvalue())["status"]
            with patch.object(integrity, "mount_identity", side_effect=lambda _: identity), \
                    patch.object(integrity, "tree_digest", return_value=("digest", 1)) as hash_tree:
                self.assertEqual(status(), "not_recorded")
                integrity.check("defer", target, root)
                self.assertEqual(status(), "deferred")
                hash_tree.assert_not_called()
                integrity.check("record", target, root)
                self.assertEqual(status(), "recorded")
                integrity.check("verify", target, root)
                self.assertEqual(status(), "verified")
                original, = root.glob("integrity-*.json")
                content = original.read_bytes()
                identity[:] = ["boot", "another-mount"]
                self.assertEqual(status(), "stale")
                integrity.check("begin-full", target, root)
                hash_tree.side_effect = OSError("read failed")
                with self.assertRaisesRegex(OSError, "read failed"):
                    integrity.check("record", target, root)
                self.assertEqual(status(), "failed")
                self.assertFalse(original.exists())
                self.assertIn(content, [p.read_bytes() for p in root.glob("integrity-*.json")])

    def test_reused_kernel_identity_never_reuses_previous_cycle(self):
        import json
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()) as output, \
                patch.object(integrity, "mount_identity", return_value=["boot", "42"]), \
                patch.object(integrity, "tree_digest", return_value=("digest", 1)) as tree:
            root, target = Path(tmp), "/investigation/test"
            def status():
                output.seek(0)
                output.truncate()
                integrity.check("status", target, root)
                return json.loads(output.getvalue())
            integrity.check("begin-full", target, root)
            integrity.check("record", target, root)
            old = status()["reference"]
            integrity.check("verify", target, root)
            with patch("builtins.open", return_value=StringIO("")):
                # end reads state via Path.read_text and mountinfo via builtins.open.
                integrity.check("end", target, root)
            self.assertIsNone(status()["reference"])
            integrity.check("begin-fast", target, root)
            self.assertEqual(status()["status"], "deferred")
            self.assertIsNone(status()["reference"])
            before = tree.call_count
            with self.assertRaises(ValueError):
                integrity.check("verify", target, root)
            self.assertEqual(tree.call_count, before)
            integrity.check("begin-full", target, root)
            integrity.check("record", target, root)
            self.assertNotEqual(status()["reference"]["cycle"], old["cycle"])
            self.assertIn(old, [json.loads(p.read_text()) for p in root.glob("integrity-*.json")])
            with self.assertRaisesRegex(ValueError, "baseline already exists"):
                integrity.check("record", target, root)

    def test_progress_does_not_repeat_tree_walk_and_block_size_preserves_digest(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(integrity, "require_mount"), \
                patch.object(integrity.os, "fwalk", wraps=integrity.os.fwalk) as walk:
            root = Path(tmp)
            (root / "large").write_bytes(b"0123456789abcdef" * 327680)
            expected = integrity.tree_digest(root, "fixture", block_size=1024 * 1024)
            walk.reset_mock()
            events = []
            result = integrity.tree_digest(root, "fixture", progress=lambda *args: events.append(args))
            self.assertEqual(result, expected)
            self.assertEqual(walk.call_count, 1)
            self.assertEqual(events[0][2], -1)
            self.assertEqual(events[-1][1:3], (5242880, 5242880))
