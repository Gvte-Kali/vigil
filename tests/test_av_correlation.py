import tempfile
import unittest
from pathlib import Path
from vigil.av_correlation import correlated_files, recorded_indicators


class CorrelationTest(unittest.TestCase):
    def test_exact_paths_and_independent_engines(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "clamav_test.log"
            log.write_text("/a: Demo FOUND\n/b: Heuristics.Encrypted.Zip FOUND\n")
            findings = [{"path": "/a", "tool": "yara", "severity": "suspicious"},
                        {"path": "/b", "tool": "yara", "severity": "suspicious"},
                        {"path": "/c", "tool": "pdf", "severity": "suspicious"},
                        {"path": "/c", "tool": "pdfid", "severity": "suspicious"},
                        {"path": "/a", "tool": "yara", "severity": "suspicious"}]
            self.assertEqual(correlated_files(recorded_indicators([log], {"findings": findings})),
                             [{"path": "/a", "engines": ["ClamAV", "YARA"]}])
