"""Regression tests for conservative YARA qualification."""
import unittest
from types import SimpleNamespace
from vigil.av_enrichment import qualify_yara


class QualificationTests(unittest.TestCase):
    def match(self, name, namespace="community_example"):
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

    def test_unknown_malware_rules_remain_suspicious(self):
        self.assertEqual(qualify_yara(self.match("android_meterpreter"), "pdf"), "suspicious")


if __name__ == "__main__":
    unittest.main()
