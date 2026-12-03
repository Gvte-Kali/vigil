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

    def test_finding_priority_keeps_mixed_files_together(self):
        records = [("yara", "uninspected", "limit", ""), ("ClamAV", "threat", "Demo", "")]
        self.assertEqual(self.pdf.finding_priority(records), 0)
        self.assertEqual(self.pdf.finding_priority([records[0]]), 2)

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

    @unittest.skipUnless(importlib.util.find_spec("pypdf"), "pypdf not installed")
    def test_antivirus_cover_navigation_and_evidence(self):
        from pypdf import PdfReader
        from scripts.pdf.demo_reports import build_demos

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            build_demos(root, 18)
            for lang, verdict, summary_title, annex_title in (
                ("fr", "menaces détectées", "Synthèse exécutive", "Annexe technique par moteur"),
                ("en", "threats detected", "Executive summary", "Technical appendix by engine"),
            ):
                with self.subTest(lang=lang):
                    pdf = PdfReader(root / lang / "antivirus.pdf")
                    cover = pdf.pages[0].extract_text()
                    self.assertIn("Démonstration_Atlas", cover)
                    self.assertIn(verdict, cover.lower())
                    self.assertIn("Camille Test", cover)
                    self.assertIn("ATLAS-026", cover)
                    self.assertNotIn(summary_title, cover)
                    self.assertNotIn("ClamAV 1.4.3", cover)
                    self.assertTrue(all(page.images for page in pdf.pages))
                    self.assertTrue(pdf.pages[1].get("/Annots"))
                    self.assertTrue(pdf.outline[0].title.startswith("01. " + summary_title))
                    pages = [pdf.get_destination_page_number(entry) for entry in pdf.outline]
                    self.assertEqual(pages, sorted(pages))
                    self.assertEqual(pages[0], 2)
                    self.assertEqual(pages[-1], len(pdf.pages) - 1)
                    self.assertTrue(any(annex_title in entry.title for entry in pdf.outline))
                    titles = [entry.title.split(". ", 1)[1] for entry in pdf.outline]
                    clamav_title = "Analyse antivirus ClamAV" if lang == "fr" else "ClamAV antivirus analysis"
                    findings_title = "Détections par fichier" if lang == "fr" else "Findings by file"
                    self.assertLess(titles.index(clamav_title), titles.index(findings_title))
                    self.assertLess(titles.index(findings_title), titles.index(annex_title))
                    all_text = " ".join(page.extract_text() for page in pdf.pages[2:])
                    for value in ("Ωμέγα", r"Sauvegarde\2026", "Demo_Audit_000",
                                  "Demo.Signature", "synthetic finding", "fixture"):
                        self.assertIn(value, all_text)
                    self.assertIn("ClamAV, YARA", " ".join(all_text.split()))
                    grouped = all_text[all_text.index(findings_title):all_text.index(annex_title)]
                    self.assertLess(grouped.index("Demo.Signature"), grouped.index("Demo_Audit_000"))
                    priority = "Découvertes prioritaires" if lang == "fr" else "Priority findings"
                    self.assertIn(priority, titles)
                    self.assertLess(titles.index(priority), titles.index(clamav_title))
                    multi = PdfReader(root / lang / "multi.pdf")
                    evidence = " ".join(page.extract_text() for page in multi.pages)
                    self.assertIn(f"{7:064x}", evidence)
                    self.assertIn("2026-12-02T10:15:00+01:00", evidence)
                    self.assertIn("/investigation/Atlas", evidence)

    @unittest.skipUnless(importlib.util.find_spec("pypdf"), "pypdf not installed")
    def test_all_standalone_kinds_render_in_both_languages(self):
        from pypdf import PdfReader

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            payload = root / "report.json"
            payload.write_text('{"date":"2026-12-02","total_files":0}', encoding="utf-8")
            log = root / "clamav_empty_20261202_120000.log"
            log.write_text("ERROR Example intentionally incomplete log", encoding="utf-8")
            for language in ("fr", "en"):
                with patch.dict(os.environ, {"VIGIL_LANG": language}):
                    for kind in sorted(set(self.pdf.REPORT_META) - {"multi"}):
                        with self.subTest(kind=kind, language=language):
                            path = self.pdf.build_report(kind, log if kind == "clamav" else payload,
                                                         "Operator", "", root, sys_config={})
                            result = PdfReader(path)
                            self.assertIn(self.pdf._report_meta(kind)["title"],
                                          " ".join(result.pages[0].extract_text().split()))
                            self.assertGreaterEqual(len(result.pages), 4)
                            self.assertGreaterEqual(result.get_destination_page_number(result.outline[0]), 2)
                            if kind == "clamav":
                                cover = result.pages[0].extract_text()
                                self.assertNotIn("AUCUNE MENACE", cover)
                                self.assertNotIn("NO THREATS", cover)


if __name__ == "__main__":
    unittest.main()
