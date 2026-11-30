"""Pinned context downgrades must not affect malware signatures or changed sources."""
import unittest
from types import SimpleNamespace
from vigil.av_enrichment import REVIEWED_INFORMATIONAL, REVIEWED_PDF_CONDITIONAL, yara_qualification


class ReviewedQualificationTests(unittest.TestCase):
    def test_exact_reviewed_rules_informational(self):
        for (namespace, rule), reason in REVIEWED_INFORMATIONAL.items():
            kind = "pdf" if rule in {"multiple_versions", "multiple_filtering", "invalid_trailer_structure"} else "ole"
            match = SimpleNamespace(namespace=namespace, rule=rule)
            with self.subTest(rule=rule):
                self.assertEqual(yara_qualification(match, kind)[0], "informational")
                self.assertTrue(reason)

    def test_revision_change_is_not_trusted(self):
        namespace, rule = next(iter(REVIEWED_INFORMATIONAL))
        changed = namespace[:-1] + ("a" if namespace[-1] != "a" else "b")
        match = SimpleNamespace(namespace=changed, rule=rule)
        self.assertEqual(yara_qualification(match, "pdf")[0], "suspicious")

    def test_pdf_base64_requires_valid_clean_parser(self):
        (namespace, rule), _ = next(iter(REVIEWED_PDF_CONDITIONAL.items()))
        match = SimpleNamespace(namespace=namespace, rule=rule)
        self.assertEqual(yara_qualification(match, "pdf", pdf_features=[])[0], "informational")
        self.assertEqual(yara_qualification(match, "pdf", pdf_features=None)[0], "suspicious")
        self.assertEqual(yara_qualification(match, "pdf", pdf_features=[("JavaScript", 1)])[0], "suspicious")
        self.assertEqual(yara_qualification(match, "pe", pdf_features=[])[0], "suspicious")

    def test_native_custom_rules_still_suspicious(self):
        for namespace in ("vigil", "custom"):
            match = SimpleNamespace(namespace=namespace, rule="multiple_versions")
            self.assertEqual(yara_qualification(match, "pdf")[0], "suspicious")

if __name__ == "__main__":
    unittest.main()
