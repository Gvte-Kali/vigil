import unittest
from types import SimpleNamespace
from vigil.av_enrichment import yara_qualification


class AndroidContextTests(unittest.TestCase):
    def match(self, identifiers, rule="android_meterpreter"):
        return SimpleNamespace(namespace="community_254d1b0de30b47e2e0f246bfc9c8ea0fa1fbb4e2b07523643df6f3434964926f",
                               rule=rule, strings=[SimpleNamespace(identifier=i) for i in identifiers])

    def test_generic_pdf(self):
        self.assertEqual(yara_qualification(self.match(["$stopEval"]), "pdf", pdf_features=[])[0], "informational")

    def test_active_or_unparsed_pdf(self):
        for features in (None, [("JS", 1)], [("EmbeddedFile", 1)]):
            self.assertEqual(yara_qualification(self.match(["$stopEval"]), "pdf", pdf_features=features)[0], "suspicious")

    def test_other_matches_remain_suspicious(self):
        for identifiers in ([], ["$checkPK"], ["$stopEval", "$checkHp"]):
            self.assertEqual(yara_qualification(self.match(identifiers), "pdf", pdf_features=[])[0], "suspicious")

    def test_other_format_or_rule(self):
        self.assertEqual(yara_qualification(self.match(["$stopEval"]), "zip", pdf_features=[])[0], "suspicious")
        self.assertEqual(yara_qualification(self.match(["$stopEval"], "android_metasploit"), "pdf", pdf_features=[])[0], "suspicious")

    def test_changed_source(self):
        match = self.match(["$stopEval"])
        match.namespace = "community_" + "b" * 64
        self.assertEqual(yara_qualification(match, "pdf", pdf_features=[])[0], "suspicious")
