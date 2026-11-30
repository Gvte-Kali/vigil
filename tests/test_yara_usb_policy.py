import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from vigil import yara_catalogue as catalogue


class USBPolicyTest(unittest.TestCase):
    def test_categories(self):
        for category in catalogue.USB_MALWARE_CATEGORIES:
            self.assertTrue(catalogue.usb_source_allowed("reversinglabs", f"yara/{category}/sample.yara"))
        for path in ("yara/pua/sample.yara", "yara/certificate/blocklist.yara", "yara/trojan/deprecated.yara", None):
            self.assertFalse(catalogue.usb_source_allowed("reversinglabs", path))

    def test_profiles_share_selection(self):
        digest = "a" * 64
        meta = {"sources": {digest: "rule sample { condition: true }"},
                "source_paths": {digest: "yara/trojan/sample.yara"}}
        with patch.object(catalogue, "status", return_value={"reversinglabs": meta, "community": meta}):
            standard = catalogue.sources("standard")
            self.assertEqual(standard, catalogue.sources("deep"))
            self.assertEqual(list(standard), ["reversinglabs_" + digest])

    def test_missing_provenance_excluded(self):
        self.assertFalse(catalogue.usb_source_allowed("reversinglabs", None))

    def test_unapproved_install_rejected(self):
        with self.assertRaises(ValueError):
            catalogue.install("community")

    def test_purge_preserves_custom_and_approved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "catalogue"
            store.mkdir()
            custom = root / "custom.yar"
            custom.write_text("custom")
            for key in catalogue.SOURCES:
                (store / (key + ".json")).write_text("{}")
            with patch.object(catalogue, "STORE", store):
                catalogue.purge_legacy(lambda _: None)
            self.assertEqual(list(store.glob("*.json")), [store / "reversinglabs.json"])
            self.assertEqual(custom.read_text(), "custom")
