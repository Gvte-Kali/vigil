import importlib.util
import io
import json
import time
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("scan_progress", Path(__file__).resolve().parents[1] / "scripts/clamav/vigil_scan_progress.py")
progress = importlib.util.module_from_spec(spec)
spec.loader.exec_module(progress)


class ScanProgressTest(unittest.TestCase):
    def test_silent_engine_keeps_heartbeat_and_preserves_log(self):
        def source():
            yield b"one: OK\n"
            time.sleep(.16)
            yield b"two: Test FOUND\n"
            yield b"three: Heuristics.Encrypted.Zip FOUND\n"
        log, output = io.BytesIO(), io.StringIO()
        self.assertEqual(progress.monitor(source(), log, 3, output, embedded=True, interval=.03), 0)
        frames = [json.loads(line.split(" ", 1)[1]) for line in output.getvalue().split("\n") if line.startswith("\x1eVIGIL_PROGRESS ")]
        self.assertGreaterEqual(len(frames), 3)
        self.assertTrue(all(not f["done"] and f["percent"] < 100 for f in frames))
        self.assertEqual(log.getvalue(), b"one: OK\ntwo: Test FOUND\nthree: Heuristics.Encrypted.Zip FOUND\n")

    def test_count_does_not_follow_symlinks(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "file").write_text("data")
            (root / "alias").symlink_to(root / "file")
            self.assertEqual(progress.count_files(root), 1)

    def test_partition_progress_uses_global_offset(self):
        def source():
            yield b"one: OK\n"
            time.sleep(.08)
        output = io.StringIO()
        progress.monitor(source(), io.BytesIO(), 10, output, embedded=True, interval=.02,
                         offset=10, global_total=20, target_index=2, target_count=2)
        frames = [json.loads(line.split(" ", 1)[1]) for line in output.getvalue().split("\n") if line.startswith("\x1eVIGIL_PROGRESS ")]
        self.assertTrue(any(f["percent"] == 55 for f in frames))
        self.assertTrue(all("target 2/2" in f["detail"] for f in frames))

    def test_unknown_inventory_reports_last_result_and_never_invents_percentage(self):
        def source():
            yield b"part/a: OK\n"
            yield b"part/b: Heuristics.Encrypted.Zip FOUND\n"
            yield b"part/c: fixture ERROR\n"
            time.sleep(.08)
        log, output = io.BytesIO(), io.StringIO()
        self.assertEqual(progress.monitor(source(), log, -1, output, embedded=True, interval=.02), 0)
        frames = [json.loads(line.split(" ", 1)[1]) for line in output.getvalue().split("\n") if line.startswith("\x1eVIGIL_PROGRESS ")]
        self.assertTrue(all(frame["percent"] is None for frame in frames))
        self.assertTrue(any("encrypted 1 | errors 1" in frame["detail"] for frame in frames))
        self.assertTrue(any("last result 'part/b'" in frame["detail"] for frame in frames))
