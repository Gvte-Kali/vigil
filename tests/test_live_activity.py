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
