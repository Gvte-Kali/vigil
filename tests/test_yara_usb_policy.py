import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from vigil import yara_catalogue as catalogue


class USBPolicyTest(unittest.TestCase):
    def test_purge_preserves_custom(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "catalogue"
            store.mkdir()
            custom = root / "custom.yar"
            custom.write_text("custom")
            for key in catalogue.SOURCES:
                (store / (key + ".json")).write_text("{}")
            (store / "unmanaged.json").write_text("{}")
            with patch.object(catalogue, "STORE", store):
                catalogue.purge_legacy(lambda _: None)
            self.assertEqual(list(store.glob("*.json")), [store / "unmanaged.json"])
            self.assertEqual(custom.read_text(), "custom")
