import io
import time
import unittest
from unittest.mock import patch
from vigil.progress import LiveActivity


class LiveActivityTest(unittest.TestCase):
    def test_silent_stage_heartbeat(self):
        stream = io.StringIO()
        with patch.dict("os.environ", {"VIGIL_EMBEDDED_TERMINAL": "1"}):
            with LiveActivity("enrichment", stream=stream, interval=.02) as activity:
                activity.update("YARA matching", 5)
                time.sleep(.09)
        self.assertIn("YARA matching", stream.getvalue())
        self.assertGreaterEqual(stream.getvalue().count("VIGIL_PROGRESS"), 3)
        self.assertNotIn('"done": true', stream.getvalue())

    def test_noninteractive_output_is_quiet(self):
        stream = io.StringIO()
        with patch.dict("os.environ", {"VIGIL_EMBEDDED_TERMINAL": "0"}):
            with LiveActivity("enrichment", stream=stream):
                pass
        self.assertEqual(stream.getvalue(), "")

    def test_recent_rate_expires_and_activity_reports_outcome_without_fake_percent(self):
        import json
        from vigil.progress import RecentRate

        now = [0.0]
        rate = RecentRate(clock=lambda: now[0])
        now[0] = 2
        rate.observe(8)
        self.assertEqual(rate.rate(), 4)
        now[0] = 18
        self.assertIsNone(rate.rate())
        stream = io.StringIO()
        with self.assertRaises(KeyboardInterrupt):
            with LiveActivity("fixture", stream=stream, embedded=True, interval=.01):
                raise KeyboardInterrupt
        last = json.loads(stream.getvalue().split("\n")[-2].split(" ", 1)[1])
        self.assertEqual(last["status"], "Cancelled")
        self.assertTrue(last["done"])
        self.assertIsNone(last["percent"])

    def test_inventory_runner_preserves_exit_code_stdout_and_diagnostics(self):
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / "raw-errors"
            progress = Path(__file__).resolve().parents[1] / "vigil/progress.py"
            result = subprocess.run(
                [sys.executable, str(progress), "Inventory", str(log), sys.executable,
                 "-c", "import os; os.write(1,b'raw\\x00'); os.write(2,b'error\\xff'); raise SystemExit(1)"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5,
            )
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, b"raw\0")
            self.assertEqual(log.read_bytes(), b"error\xff")

    def test_inventory_interruption_reaps_the_child(self):
        import os
        import signal
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as temp:
            progress = Path(__file__).resolve().parents[1] / "vigil/progress.py"
            with subprocess.Popen(
                [sys.executable, str(progress), "Inventory", temp + "/errors",
                 sys.executable, "-c", "import os,time; print(os.getpid(), flush=True); time.sleep(20)"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            ) as process:
                try:
                    child = int(process.stdout.readline())
                    process.send_signal(signal.SIGINT)
                    self.assertEqual(process.wait(timeout=5), 130)
                    with self.assertRaises(ProcessLookupError):
                        os.kill(child, 0)
                finally:
                    if process.poll() is None:
                        process.kill()
