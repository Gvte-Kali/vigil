"""Safety and deterministic detection tests; no root or USB device required."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from vigil import av_enrichment


class AVEnrichmentTest(unittest.TestCase):
    def test_profiles_only_standard_and_deep(self):
        self.assertEqual(set(av_enrichment.PROFILE_CONFIG), {"standard", "deep"})

    def test_scripts_pdf_and_autorun(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "start.ps1").write_text("powershell -EncodedCommand ZgA=", encoding="utf-8")
            (root / "autorun.inf").write_text("[autorun]\nopen=setup.exe", encoding="utf-8")
            (root / "sample.pdf").write_bytes(b"%PDF-1.6\n1 0 obj\n<< /OpenAction 2 0 R >>\n")
            with patch.object(av_enrichment.shutil, "which", return_value=None), patch.object(av_enrichment, "compile_yara_snapshot", return_value=(object(), None, "test")):
                with patch.object(av_enrichment, "PROFILE_CONFIG", {
                    "standard": {**av_enrichment.PROFILE_CONFIG["standard"], "yara_max": 0},
                    "deep": av_enrichment.PROFILE_CONFIG["deep"],
                }):
                    result = av_enrichment.run_scan([root], "standard")
            found = {(f["tool"], f["code"]) for f in result["findings"]}
            self.assertIn(("scripts", "obfuscation"), found)
            self.assertIn(("autorun", "autorun_present"), found)
            self.assertEqual(sum(result["informational_summary"].get(key, 0) for key in ("pdf:openaction", "pdfid:openaction")), 1)
            self.assertEqual(result["counts"]["files"], 3)
            self.assertEqual(result["verdict"], "suspicious")

    def test_does_not_follow_file_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "media"
            root.mkdir()
            outside = Path(directory) / "outside.ps1"
            outside.write_text("powershell -EncodedCommand ZgA=")
            (root / "link.ps1").symlink_to(outside)
            (root / "real.txt").write_text("safe")
            result = av_enrichment.run_scan([root], "standard")
            self.assertEqual(result["counts"]["files"], 1)
            self.assertNotIn(str(outside), str(result["findings"]))

    def test_encrypted_zip_is_not_claimed_clean(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(av_enrichment, "inspect_zip", return_value=(True, False)):
                (root / "secret.zip").write_bytes(b"PK\x03\x04test")
                result = av_enrichment.run_scan([root], "standard")
            self.assertTrue(any(f["code"] == "encrypted" for f in result["findings"]))
            self.assertEqual(result["verdict"], "incomplete")

    def test_binary_masquerade(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "photo.jpg").write_bytes(b"MZ" + b"\x00" * 100)
            result = av_enrichment.run_scan([root], "standard")
            self.assertTrue(any(f["code"] == "hidden_pe" for f in result["findings"]))

    def test_high_entropy_deep_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "blob.bin").write_bytes(bytes(range(256)) * 300)
            standard = av_enrichment.run_scan([root], "standard")
            deep = av_enrichment.run_scan([root], "deep")
            self.assertFalse(any(f["tool"] == "entropy" for f in standard["findings"]))
            self.assertEqual(deep["informational_summary"].get("entropy:high_entropy"), 1)
            self.assertFalse(any(f["tool"] == "entropy" for f in deep["findings"]))

    def test_unavailable_optional_yara_is_coverage_issue(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "sample.txt").write_text("safe")
            with patch.object(av_enrichment, "compile_yara_snapshot",
                              return_value=(None, "yara-python unavailable", None)):
                result = av_enrichment.run_scan([root], "standard")
            self.assertEqual(result["coverage"], "partial")
            self.assertIn("yara-python unavailable", result["coverage_issues"])

    def test_real_bundled_yara_rules_when_installed(self):
        try:
            import yara
        except ImportError:
            self.skipTest("optional yara-python not installed")
        yara.compile(filepath=str(av_enrichment.RULES))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "script.ps1").write_text("powershell -EncodedCommand ZgA=")
            (root / "eicar.ps1").write_bytes(b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*")
            result = av_enrichment.run_scan([root], "standard")
            self.assertEqual({f["code"] for f in result["findings"] if f["tool"] == "yara"},
                             {"Vigil_EICAR_Test_File"})
            self.assertEqual(result["engines"]["yara"], "ok")

    def test_optional_pdfid_is_used_if_available(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "active.pdf").write_bytes(b"%PDF-1.6\n")
            with patch.object(av_enrichment, "pdfid_scan",
                              return_value=[("OpenAction", 1)]) as pdfid:
                def executable(name):
                    return "/usr/bin/pdfid" if name == "pdfid" else None
                with patch.object(av_enrichment.shutil, "which", side_effect=executable):
                    result = av_enrichment.run_scan([root], "standard")
            self.assertEqual(result["engines"]["pdfid"], "ok")
            self.assertEqual(result["informational_summary"].get("pdfid:openaction"), 1)
            pdfid.assert_called_once()

    def test_cli_writes_an_atomic_json_record(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "media"
            root.mkdir()
            (root / "start.ps1").write_text("powershell -EncodedCommand ZgA=")
            output = Path(directory) / "result.json"
            with patch.object(av_enrichment.os, "geteuid", return_value=1000):
                result = av_enrichment.main(["--root", str(root), "--profile", "standard",
                                             "--output", str(output)])
            self.assertIn(result, (0, 2))
            record = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(record["profile"], "standard")
            self.assertEqual(record["counts"]["files"], 1)
            self.assertTrue(any(f["tool"] in {"scripts", "yara"} for f in record["findings"]))

    def test_isolated_worker_rejects_bad_kind(self):
        with self.assertRaises(ValueError):
            av_enrichment.parser_worker("unknown", "/tmp/file")


if __name__ == "__main__":
    unittest.main()
