import unittest
from vigil.av_enrichment import qualify_pdf_features


class PDFContextTests(unittest.TestCase):
    def test_parser_prevents_raw_duplicate(self):
        rows = list(qualify_pdf_features([("JS", 1)], b"/JS /AA"))
        self.assertEqual([(r[0], r[1], r[2]) for r in rows], [("pdfid", "js", "suspicious")])

    def test_empty_parser_result(self):
        self.assertEqual(list(qualify_pdf_features([], b"/JS")), [])

    def test_common_features_informational(self):
        rows = list(qualify_pdf_features([("OpenAction", 1), ("EmbeddedFile", 2)], b""))
        self.assertTrue(all(r[2] == "informational" for r in rows))

    def test_raw_fallback(self):
        rows = list(qualify_pdf_features(None, b"/JS /JScript /Launch"))
        self.assertEqual({r[1] for r in rows}, {"js", "launch"})
        self.assertTrue(all(r[2] == "suspicious" for r in rows))

    def test_active_features_remain_suspicious(self):
        rows = list(qualify_pdf_features([("JavaScript", 1), ("AA", 1), ("Launch", 1)], b""))
        self.assertTrue(all(r[2] == "suspicious" for r in rows))


if __name__ == "__main__":
    unittest.main()
