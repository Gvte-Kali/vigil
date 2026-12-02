"""Layout regressions for lengthy YARA/format findings and census tree views."""
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/pdf/vigil_pdf.py"


@unittest.skipUnless(importlib.util.find_spec("reportlab"), "reportlab not installed")
class PDFLayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("vigil_pdf_layout", SCRIPT)
        cls.pdf = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.pdf)

    def test_tree_preserves_hierarchy_and_direct_counts(self):
        rows = self.pdf.directory_tree_rows([
            {"dir": "alpha/beta", "count": 2},
            {"dir": "alpha/gamma", "count": 3},
            {"dir": ".", "count": 1},
            {"dir": "zeta", "count": 4},
        ])
        self.assertEqual(rows[0], (".", 1, "."))
        self.assertEqual({path: count for _, count, path in rows}, {
            ".": 1, "alpha": 0, "alpha/beta": 2,
            "alpha/gamma": 3, "zeta": 4,
        })
        labels = [label for label, _, _ in rows]
        self.assertTrue(any("+-- alpha" in row for row in labels))
        self.assertTrue(any("beta" in row and "/" not in row for row in labels))

    def test_long_format_and_tree_cells_fit_a4_content(self):
        styles = self.pdf.build_styles()
        very_long = "x" * 250
        tree = self.pdf.directory_tree_table(
            [{"dir": "a/" + very_long, "count": 4}], styles)
        self.assertLessEqual(sum(tree._colWidths), 170 * self.pdf.mm + 1)
        rows = [(very_long, "jpg", "application/x-dosexec", very_long)]
        formatted = self.pdf.av_detail_table(
            ["Path", "Ext.", "Actual", "Expected"], rows, [65, 17, 44, 44], styles)
        self.assertLessEqual(sum(formatted._colWidths), 170 * self.pdf.mm + 1)
        self.assertIsInstance(formatted._cellvalues[1][0], self.pdf._ReportParagraph)

    def test_antivirus_scan_tree_keeps_counts_and_wraps_long_mount_names(self):
        styles = self.pdf.build_styles()
        reports = [
            {"target": "/investigation/sdb/sdb1/" + "q" * 170,
             "scanned": "28", "infected": "2"},
            {"target": "/investigation/sdb/sdb2", "scanned": "13", "infected": "0"},
        ]
        table = self.pdf.scan_directory_tree_table(reports, styles)
        self.assertLessEqual(sum(table._colWidths), 170 * self.pdf.mm + 1)
        self.assertEqual(len(table._cellvalues), 6)
        self.assertEqual(table._cellvalues[-1][1].getPlainText(), "13")
        self.assertEqual(table._cellvalues[-1][2].getPlainText(), "0")

    def test_generate_census_pdf_with_deep_tree_and_long_mismatch(self):
        try:
            from pypdf import PdfReader
        except ImportError:
            self.skipTest("pypdf unavailable")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "census.json"
            long_name = "long_" + "Z" * 220 + ".jpg"
            nested = "/".join(["evidence", "documents", "attachments", "deep", long_name])
            data = {
                "date": "2026-12-02", "total_files": 3,
                "duplicate_count": 0, "duplicate_groups": 0,
                "safe_filtered_count": 0, "checksafe_active": False,
                "mismatch_count": 1,
                "mismatch_files": [{"path": nested, "extension": "jpg",
                                    "mime_type": "application/x-dosexec",
                                    "expected_format": "image/jpeg"}],
                "dir_stats": [{"dir": "evidence/documents/attachments/deep", "count": 2},
                              {"dir": "evidence", "count": 1}],
            }
            source.write_text(json.dumps(data), encoding="utf-8")
            for language in ("fr", "en"):
                with self.subTest(language=language), patch.dict(os.environ, {"VIGIL_LANG": language}):
                    result = self.pdf.build_report(
                        "census", str(source), "Analyst", "Test", str(root),
                        sys_config={"entity_name": "Test"},
                    )
                self.assertGreater(Path(result).stat().st_size, 5000)
                text = " ".join(page.extract_text() or "" for page in PdfReader(result).pages)
                self.assertIn("application/x-dosexec", text)
                self.assertIn("attachments", text)


if __name__ == "__main__":
    unittest.main()
