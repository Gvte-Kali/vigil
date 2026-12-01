import unittest
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path
from vigil.av_enrichment import pdfid_scan


class ScanRegressionTests(unittest.TestCase):
    @patch("vigil.av_enrichment.subprocess.run")
    def test_incomplete_pdfid(self, run):
        run.return_value = SimpleNamespace(returncode=0, stdout="unexpected output")
        with self.assertRaises(ValueError):
            pdfid_scan(Path("sample.pdf"), "pdfid", 10)

    @patch("vigil.av_enrichment.subprocess.run")
    def test_obfuscated_pdfid(self, run):
        run.return_value = SimpleNamespace(returncode=0, stdout="/JavaScript 1(1)\n/JS 0\n/OpenAction 0\n/AA 0\n/Launch 0\n/EmbeddedFile 0")
        self.assertEqual(pdfid_scan(Path("sample.pdf"), "pdfid", 10), [("JavaScript", 1)])
