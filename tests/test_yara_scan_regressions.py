import unittest
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path
from vigil.yara_catalogue import repair_source, excluded_utility
from vigil.av_enrichment import pdfid_scan


class ScanRegressionTests(unittest.TestCase):
    def test_domain_utility(self):
        self.assertTrue(excluded_utility("community", "utils/domain.yar"))
        self.assertFalse(excluded_utility("custom", "utils/domain.yar"))

    def test_poetrat_repair(self):
        original = "$grammer_massacre = /BADD|Bad Error Happened|/"
        fixed = repair_source("community", "malware/RAT_PoetRATPython.yar", original)
        self.assertEqual(fixed, "$grammer_massacre = /BADD|Bad Error Happened/")
        self.assertEqual(repair_source("custom", "malware/RAT_PoetRATPython.yar", original), original)

    @patch("vigil.av_enrichment.subprocess.run")
    def test_incomplete_pdfid(self, run):
        run.return_value = SimpleNamespace(returncode=0, stdout="unexpected output")
        with self.assertRaises(ValueError):
            pdfid_scan(Path("sample.pdf"), "pdfid", 10)

    @patch("vigil.av_enrichment.subprocess.run")
    def test_obfuscated_pdfid(self, run):
        run.return_value = SimpleNamespace(returncode=0, stdout="/JavaScript 1(1)\n/JS 0\n/OpenAction 0\n/AA 0\n/Launch 0\n/EmbeddedFile 0")
        self.assertEqual(pdfid_scan(Path("sample.pdf"), "pdfid", 10), [("JavaScript", 1)])
