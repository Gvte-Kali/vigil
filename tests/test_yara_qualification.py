"""Regression tests for conservative YARA qualification."""
import unittest
from types import SimpleNamespace
from vigil.av_enrichment import qualify_yara, yara_qualification


class QualificationTests(unittest.TestCase):
    def match(self, name, namespace="community_" + "a" * 64):
        return SimpleNamespace(rule=name, namespace=namespace)

    def test_generic_extractors(self):
        for name in ("domain", "IP", "url", "BASE64_table"):
            with self.subTest(name=name):
                self.assertEqual(qualify_yara(self.match(name), "pdf"), "informational")

    def test_analyst_rules_are_not_downgraded(self):
        for namespace in ("vigil", "custom"):
            self.assertEqual(qualify_yara(self.match("domain", namespace), "pdf"), "suspicious")

    def test_virtualization_context(self):
        self.assertEqual(qualify_yara(self.match("Qemu_Detection"), "pdf"), "informational")
        self.assertEqual(qualify_yara(self.match("Qemu_Detection"), "pe"), "suspicious")

    def test_same_name_other_collection(self):
        self.assertEqual(qualify_yara(self.match("domain", "elastic_" + "b" * 64), "pdf"), "suspicious")

    def test_unknown_origin(self):
        self.assertEqual(yara_qualification(self.match("domain", "community_fake"), "pdf"),
                         ("suspicious", "unknown_origin"))

    def test_qualification_reason(self):
        self.assertEqual(yara_qualification(self.match("domain"), "pdf"),
                         ("informational", "community_generic_indicator"))

    def test_unknown_malware_rules_remain_suspicious(self):
        self.assertEqual(qualify_yara(self.match("android_meterpreter"), "pdf"), "suspicious")


if __name__ == "__main__":
    unittest.main()
