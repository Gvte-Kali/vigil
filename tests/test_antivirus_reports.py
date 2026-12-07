import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from vigil.antivirus_reports import antivirus_reports, delete_antivirus_report, publish_report, report_name, scan_summary
from vigil.storage import antivirus_case, case_storage_directory, database


START = "2026-11-26T14:22:35+01:00"
ROOT = Path(__file__).resolve().parents[1]


def fixture(run, *, text="", expected=1, errors=0, infected=0):
    run.mkdir(parents=True, exist_ok=True)
    (run / "usb-triage.json").write_text(
        '{"hid_count":0,"baseline_count":1,"after_count":2,"new_count":1,"block_fail_count":0}'
    )
    (run / "support.txt").write_text("Support synthétique")
    (run / "scan-coverage.tsv").write_text(f"{expected} {errors}\n")
    (run / "clamav_fixture_20261126_142235.log").write_text(
        f"{text}\n----------- SCAN SUMMARY -----------\nScanned files: 1\nInfected files: {infected}\n"
    )


def fake_generator(pdf, *_):
    pdf.write_bytes(b"%PDF-1.4 fixture")


class AntivirusReportsTest(unittest.TestCase):
    def test_clamav_warning_and_signature_qualification(self):
        spec = importlib.util.spec_from_file_location("vigil_pdf_warning_test", ROOT / "scripts/pdf/vigil_pdf.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "clamav.log"
            log.write_text("LibClamAV Warning: vba_readdir_new: Record stretches past the end of the file\n/test: Win.Test.EICAR_HDB-1 FOUND\n")
            parsed = module._parse_clamav_log(str(log))
            self.assertEqual(len(parsed["warnings"]), 1)
            self.assertEqual(len(parsed["infected_files"]), 1)
            self.assertIn("test", module.clamav_signature_category("Win.Test.EICAR-HDB-1"))
            self.assertIn("chiffré", module.clamav_signature_category("Heuristics.Encrypted.Zip"))

    def test_name_validation(self):
        self.assertEqual(report_name("", START), "rapport_antivirus_2026-11-26_14-22-35.pdf")
        self.assertEqual(report_name("Rapport équipe A", START), "Rapport équipe A.pdf")
        self.assertEqual(report_name("Original.PDF", START), "Original.PDF")
        for name in ("../escape", "a/b.pdf", "a\\b", ".hidden", "a\nb", "x" * 250):
            with self.subTest(name=name), self.assertRaises(ValueError):
                report_name(name, START)

    def test_integrity_of_result_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            fixture(run, infected=1, errors=1, text="/fixture.exe: FixtureSignature FOUND")
            summary = scan_summary(run, 0, 0)
            self.assertEqual((summary["status"], summary["threats"]), ("complete", 1))
            fixture(run, expected=3, text="WARNING: encrypted archive, skipped")
            summary = scan_summary(run, 0, 0)
            self.assertEqual(summary["status"], "partial")
            self.assertTrue(any("skipped" in issue for issue in summary["issues"]))
            pdf, status = publish_report(run, "Rapport équipe", START, "Alice", "", fake_generator, 0, 0)
            self.assertEqual(status, "partial")
            self.assertEqual(pdf.name, "Rapport équipe.pdf")
            with self.assertRaises(FileExistsError):
                publish_report(run, "Rapport équipe", START, "Alice", "", fake_generator, 0, 0)
            self.assertEqual(pdf.read_bytes(), b"%PDF-1.4 fixture")
            next_run = run / "next"
            next_run.mkdir()
            self.assertEqual(scan_summary(next_run, 125, 1)["status"], "failed")
            self.assertIsNone(scan_summary(next_run, 125, 1)["threats"])

    def test_catalogue_uses_recorded_metadata_and_leaves_legacy_result_unknown(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "cases.sqlite"
            with database(state) as connection:
                case = antivirus_case(connection, "Alice")
            custody = case_storage_directory(state, case)
            run = custody / "scan-1"
            fixture(run)
            publish_report(run, "Personnalisé", START, "Alice", "", fake_generator, 0, 0)
            legacy = custody / "scan-2"
            legacy.mkdir()
            (legacy / "rapport_clamav_historique.pdf").write_bytes(b"%PDF")
            reports = antivirus_reports(state)
            self.assertEqual([(report.path.name, report.status) for report in reports],
                             [("Personnalisé.pdf", "complete"), ("rapport_clamav_historique.pdf", "unknown")])
            self.assertIsNone(reports[1].started)
            self.assertIsNone(reports[1].threats)

    @unittest.skipUnless(importlib.util.find_spec("reportlab"), "ReportLab unavailable")
    def test_full_script_publishes_one_report_and_retains_technical_logs(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            scripts = base / "scripts"
            for name in ("clamav", "analyse", "lib"):
                (scripts / name).mkdir(parents=True)
            full = scripts / "clamav/vigil_clamav_full_scan.sh"
            shutil.copyfile(ROOT / "scripts/clamav/vigil_clamav_full_scan.sh", full)
            (base / "vigil").symlink_to(ROOT / "vigil")
            shutil.copyfile(ROOT / "scripts/lib/vigil-terminal.sh", scripts / "lib/vigil-terminal.sh")
            (scripts / "lib/vigil-device-ops.sh").write_text("vigil_device_begin() { :; }\n")
            source = base / "synthetic source"
            source.mkdir()
            (source / "plain.txt").write_text("synthetic scan input")
            (scripts / "clamav/vigil_scan_mounts.sh").write_text(
                'read_investigation_mounts() { INVESTIGATION_MOUNTS=("$VIGIL_BASE/synthetic source"); }\n'
            )
            (scripts / "analyse/vigil_usb_mount.sh").write_text(
                """echo '{"baseline_count":0,"after_count":1,"new_count":1,"hid_count":0}' > "$VIGIL_MOUNT_TRIAGE_JSON_OUT"
"""
            )
            (scripts / "analyse/vigil_usb_umount.sh").write_text("exit 0\n")
            (scripts / "clamav/vigil_clamav_scan.sh").write_text(
                r"""run="$VIGIL_ANTIVIRUS_REPORT_RUN"
echo '2 0' > "$run/scan-coverage.tsv"
printf '%s\n' '----------- SCAN SUMMARY -----------' 'Scanned files: 1' 'Infected files: 0' > "$run/clamav_fixture.log"
"""
            )
            run = base / "scan-fixture"
            run.mkdir()
            result = subprocess.run(
                ["bash", str(full), "--user", "Alice", "--report-name", "Rapport de test"],
                capture_output=True, text=True, env={**os.environ, "TERM": "dumb", "VIGIL_LANG": "fr",
                    "PATH": f"{Path(sys.executable).parent}:{os.environ['PATH']}",
                    "VIGIL_BASE": str(base), "VIGIL_LEGACY_SCAN_DIR": str(run)},
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertEqual([path.name for path in run.glob("*.pdf")], ["Rapport de test.pdf"])
            self.assertTrue((run / "usb-triage.json").is_file())
            self.assertTrue((run / "clamav_fixture.log").is_file())

    @unittest.skipUnless(importlib.util.find_spec("reportlab"), "ReportLab unavailable")
    def test_real_pdf_has_ordered_sections_and_no_success_on_partial_scan(self):
        generator = ROOT / "scripts/pdf/vigil_pdf.py"
        spec = importlib.util.spec_from_file_location("vigil_pdf", generator)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            fixture(run, expected=2)
            (run / "clamav-signatures.json").write_text(json.dumps({
                "engine": "ClamAV 1.4.3", "engine_update": "outdated", "directory": "/profile/clamav",
                "daily_version": 42, "daily_published": START, "age_hours": 192, "freshness": "stale",
                "offline": True,
            }))
            target, status = publish_report(run, "Rapport", START, "Alice", "Fixture",
                                            module.build_antivirus_report, 0, 0)
            self.assertEqual(status, "partial")
            self.assertTrue(target.read_bytes().startswith(b"%PDF-"))
            self.assertEqual(list(run.glob("*.pdf")), [target])
            if shutil.which("pdftotext"):
                contents = subprocess.check_output(["pdftotext", str(target), "-"], text=True)
                titles = ["Identification du support", "Triage USB", "Analyse antivirus ClamAV",
                          "Fichiers ignorés, erreurs et limites", "Conclusion et statut final"]
                positions = [contents.index(title) for title in titles]
                self.assertEqual(positions, sorted(positions))
                self.assertIn("TERMINÉ AVEC SUCCÈS", contents.upper())
                self.assertIn("RÉSERVES", contents.upper())
                self.assertIn("Limitée", contents)
                self.assertNotIn("SCAN INCOMPLET", contents.upper())
                self.assertIn("/profile/clamav", contents)
                self.assertIn("192 h", contents)


    def test_blocked_usb_preserves_triage_without_clamav_verdict(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            (run / "usb-triage.json").write_text(json.dumps({
                "baseline_count": 1, "after_count": 2, "new_count": 1,
                "hid_count": 1, "blocked_count": 1,
                "blacklisted_count": 0, "block_fail_count": 0,
            }))
            result = scan_summary(run, 125, 1)
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["verdict"], "indeterminate")
            self.assertEqual(result["triage"]["blocked_count"], 1)

    @unittest.skipUnless(importlib.util.find_spec("reportlab"), "ReportLab unavailable")
    def test_pdf_separates_encrypted_alerts_and_groups_indicators(self):
        generator = ROOT / "scripts/pdf/vigil_pdf.py"
        spec = importlib.util.spec_from_file_location("vigil_pdf", generator)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            fixture(run, expected=1, errors=1, infected=2, text=(
                "/investigation/test/eicar.com: Eicar-Test-Signature FOUND\\n"
                "/investigation/test/encrypted.zip: Heuristics.Encrypted.Zip FOUND"))
            (run / "scan-profile.txt").write_text("deep")
            (run / "scan-enrichment.json").write_text(json.dumps({
                "profile": "deep", "coverage": "partial",
                "coverage_issues": ["archive_unreadable: 1"],
                "findings": [
                    {"tool": "yara", "path": "/investigation/test/rapport.pdf",
                     "code": f"rule_{i}", "severity": "suspicious",
                     "detail": f"YARA match: community:rule_{i} [community_" + "a" * 64 + "]"}
                    for i in range(6)
                ],
                "informational_summary": {"yara:domain": 27},
                "counts": {"files": 2, "yara_files": 2},
                "engines": {"yara": "ok"},
            }))
            summary = scan_summary(run, 0, 0)
            self.assertEqual(summary["threats"], 1)
            self.assertEqual(summary["encrypted_alerts"], 1)
            pdf, status = publish_report(run, "Integration PDF", START, "Analyst", "Demo",
                                         module.build_antivirus_report, 0, 0)
            self.assertTrue(pdf.is_file())
            self.assertEqual(summary["verdict"], "threat")
            if shutil.which("pdftotext"):
                contents = subprocess.check_output(["pdftotext", "-layout", str(pdf), "-"], text=True)
                self.assertIn("Archives chiffrées non inspectées", contents)
                self.assertIn("Alertes ClamAV brutes", contents)
                self.assertIn("Indicateurs informatifs", contents)
                self.assertIn("rule_5", contents)
                self.assertNotIn("community_" + "a" * 64, contents)

    def test_enrichment_verdicts_and_encrypted_heuristics(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            fixture(run, expected=1, infected=1,
                    text="/investigation/test.zip: Heuristics.Encrypted.Zip FOUND")
            (run / "scan-profile.txt").write_text("standard")
            (run / "scan-enrichment.json").write_text(json.dumps({
                "profile": "standard", "coverage": "complete",
                "findings": [{"tool": "office", "path": "/investigation/a.docm",
                              "code": "vba_macro", "severity": "suspicious",
                              "detail": "VBA macro present"}],
                "coverage_issues": [], "counts": {"files": 1}, "engines": {"yara": "ok"},
            }))
            result = scan_summary(run, 0, 0)
            self.assertEqual(result["threats"], 0)
            self.assertEqual(result["encrypted_alerts"], 1)
            self.assertEqual(result["status"], "partial")
            self.assertEqual(result["verdict"], "suspicious")
            self.assertEqual(result["profile"], "standard")
            (run / "scan-enrichment.json").unlink()
            missing = scan_summary(run, 0, 0)
            self.assertTrue(any("Additional analysis missing" in x for x in missing["issues"]))

    def test_expected_empty_files_account_for_the_gap_but_symlinks_do_not(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            log = ("/investigation/example/a.txt: Empty file\n"
                   "/investigation/example/b.txt: Empty file\n"
                   "/investigation/example/link: Symbolic link\n"
                   "/investigation/example/fixture: Example FOUND")
            fixture(run, expected=3, infected=1, errors=1, text=log)
            summary = scan_summary(run, 0, 0)
            self.assertEqual((summary["status"], summary["threats"], summary["empty_files"]),
                             ("complete", 1, 2))
            fixture(run, expected=4, infected=1, errors=1, text=log)
            self.assertEqual(scan_summary(run, 0, 0)["status"], "partial")

    def test_clamav_and_yara_execution_are_independent(self):
        for state, yara_coverage, verdict in (
            ("success", "complete", "clean"),
            ("failed", "not_evaluated", "clean_reserves"),
            ("success", "limited", "clean_reserves"),
        ):
            with self.subTest(state=state, coverage=yara_coverage), tempfile.TemporaryDirectory() as directory:
                run = Path(directory)
                fixture(run)
                (run / "scan-enrichment.json").write_text(json.dumps({
                    "profile": "standard", "coverage": "complete", "findings": [],
                    "yara_status": {"execution": state, "coverage": yara_coverage},
                }))
                result = scan_summary(run, 0, 0)
                self.assertEqual(result["verdict"], verdict)
                self.assertEqual(result["clamav"]["execution"], "success")
                self.assertEqual(result["clamav"]["coverage"], "complete")
                self.assertEqual(result["yara"]["execution"], state)

    def test_clamav_positive_categories_cannot_be_downgraded_by_yara(self):
        for signature in ("Eicar-Test-Signature", "Win.Test.EICAR_HDB-1",
                          "Multios.Tool.Pwdump-10007514-0", "Win.PUA.HackTool-1",
                          "Win.Trojan.Agent-1"):
            with self.subTest(signature=signature), tempfile.TemporaryDirectory() as directory:
                run = Path(directory)
                fixture(run, expected=1, errors=1, infected=1,
                        text=f"/investigation/sample.exe: {signature} FOUND")
                (run / "scan-profile.txt").write_text("standard")
                (run / "scan-enrichment.json").write_text(json.dumps({
                    "profile": "standard", "coverage": "complete",
                    "findings": [{"tool": "yara", "path": "/investigation/sample.exe",
                                  "severity": "suspicious", "code": "TestRule"}],
                    "engines": {"yara": "ok"},
                }))
                result = scan_summary(run, 0, 0)
                self.assertEqual(result["verdict"], "threat")
                self.assertEqual(result["threats"], 1)
                self.assertEqual(result["clamav"]["execution"], "success")
                self.assertGreater(result["suspicions"], 0)

    def test_clamav_only_encrypted_remains_uninfected(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            fixture(run, expected=1, errors=1, infected=1,
                    text="/investigation/encrypted.zip: Heuristics.Encrypted.Zip FOUND")
            result = scan_summary(run, 0, 0)
            self.assertEqual(result["verdict"], "clean_reserves")
            self.assertEqual(result["threats"], 0)
            self.assertEqual(result["encrypted_alerts"], 1)

    def test_clamav_multiple_runs_keep_actionable_alerts(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            fixture(run, expected=1, errors=1, infected=1,
                    text="/investigation/a/eicar.com: Eicar-Test-Signature FOUND")
            (run / "clamav_second.log").write_text(
                "/investigation/b/encrypted.zip: Heuristics.Encrypted.Zip FOUND\n"
                "----------- SCAN SUMMARY -----------\n"
                "Scanned files: 1\nInfected files: 1\n")
            with (run / "scan-coverage.tsv").open("a") as stream:
                stream.write("1 1\n")
            result = scan_summary(run, 0, 0)
            self.assertEqual(result["verdict"], "threat")
            self.assertEqual(result["threats"], 1)
            self.assertEqual(result["clamav"]["test_alerts"], 1)
            self.assertEqual(result["clamav"]["encrypted_alerts"], 1)

    def test_partial_run_keeps_positive_detection(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            fixture(run, errors=1, infected=1, text="/investigation/test: Fixture.Malware FOUND")
            (run / "clamav_second.log").write_text("ERROR: scan failed")
            with (run / "scan-coverage.tsv").open("a") as stream:
                stream.write("1 2\n")
            result = scan_summary(run, 1, 1)
            self.assertEqual(result["clamav"]["execution"], "failed")
            self.assertEqual(result["clamav"]["return_codes"], [1, 2])
            self.assertEqual(result["verdict"], "threat")
            self.assertEqual(result["threats"], 1)

    def test_delete_removes_only_catalogue_pdf_and_prevents_resync(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "cases.sqlite"
            with database(state) as connection:
                case = antivirus_case(connection, "Alice")
            custody = case_storage_directory(state, case)
            current, legacy = custody / "scan-current", custody / "scan-legacy"
            fixture(current)
            fixture(legacy)
            modern, _ = publish_report(current, "Recent", START, "Alice", "", fake_generator, 0, 0)
            old = legacy / "rapport_clamav_old.pdf"
            old.write_bytes(b"%PDF")
            unrelated = legacy / "triage_usb.pdf"
            unrelated.write_bytes(b"%PDF")
            rows = antivirus_reports(state)
            mirror = custody / "rapports" / current.name / modern.name
            self.assertTrue(mirror.is_file())
            delete_antivirus_report(state, next(row.path for row in rows if row.path.name == old.name))
            delete_antivirus_report(state, modern)
            self.assertEqual(antivirus_reports(state), [])
            self.assertFalse(old.exists())
            self.assertFalse(modern.exists())
            self.assertFalse(mirror.exists())
            self.assertTrue(unrelated.exists())
            self.assertTrue((current / "antivirus-report.json").is_file())
            self.assertTrue(any(current.glob("clamav_*.log")))
            with self.assertRaises(ValueError):
                delete_antivirus_report(state, unrelated)
