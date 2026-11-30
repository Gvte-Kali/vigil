import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from vigil.yara_policy import load_policy
from vigil.av_enrichment import yara_qualification


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.namespace = "community_" + "a" * 64
        self.row = dict(namespace=self.namespace, rule="Example", format="pdf", reason="Reviewed test")

    def load(self, rows):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "policy.json"
            path.write_text(json.dumps({"schema_version": 1, "decisions": rows}))
            return load_policy(path)

    def test_exact_identity(self):
        policy = self.load([self.row])
        match = SimpleNamespace(namespace=self.namespace, rule="Example")
        self.assertEqual(yara_qualification(match, "pdf", policy)[0], "informational")
        self.assertEqual(yara_qualification(match, "pe", policy)[0], "suspicious")
        match.namespace = "community_" + "b" * 64
        self.assertEqual(yara_qualification(match, "pdf", policy)[0], "suspicious")

    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            self.load([self.row, self.row])

    def test_native_rejected(self):
        with self.assertRaises(ValueError):
            self.load([dict(self.row, namespace="custom")])

    def test_reason_required(self):
        with self.assertRaises(ValueError):
            self.load([dict(self.row, reason="")])
