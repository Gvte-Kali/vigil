"""Language preference, shared configuration and concurrent PDF regressions."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from typer.testing import CliRunner

from vigil import cli, entity, report_settings as settings


class ReportPreferenceTest(unittest.TestCase):
    def test_cli_persistence_and_invalid_values(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"VIGIL_DATA_DIR": directory}):
            runner = CliRunner()
            self.assertEqual(json.loads(runner.invoke(cli.app, ["--json", "reports", "show"]).output),
                             {"report_language": "auto"})
            for language in ("fr", "en", "auto"):
                result = runner.invoke(cli.app, ["--json", "reports", "set-language", language])
                self.assertEqual(result.exit_code, 0, result.output)
                self.assertEqual(settings.get_report_language(Path(directory)), language)
            invalid = runner.invoke(cli.app, ["reports", "set-language", "de"])
            self.assertNotEqual(invalid.exit_code, 0)
            self.assertEqual(settings.get_report_language(), "auto")

    def test_legacy_invalid_and_corrupt_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            path = data / "config/system.json"
            path.parent.mkdir()
            for content in ('{"entity_name": "Atlas"}', '{"report_language": "es"}', '[]', '{bad'):
                path.write_text(content)
                self.assertEqual(settings.get_report_language(data), "auto")
            with self.assertRaises(ValueError):
                settings.set_report_language("en", data)
            self.assertEqual(path.read_text(), '{bad')

    def test_entity_and_report_preference_updates_preserve_other_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            with entity.edit_system_config(data) as config:
                config["another_setting"] = True
            fields = dict.fromkeys(entity.FIELDS, "Atlas")
            with ThreadPoolExecutor(4) as pool:
                for _ in range(5):
                    tasks = [pool.submit(entity.save_entity, data, fields, b"test logo"),
                             pool.submit(settings.set_report_language, "en", data)]
                    for task in tasks:
                        task.result()
                entity.save_entity(data, fields)
            config = entity.load_entity(data)
            self.assertEqual(config["report_language"], "en")
            self.assertEqual(config["entity_name"], "Atlas")
            self.assertTrue(config["another_setting"])
            self.assertTrue((data / config["logo"]).is_file())


class ReportRenderingTest(unittest.TestCase):
    def test_languages_override_and_concurrent_documents(self):
        try:
            from pypdf import PdfReader
            from scripts.pdf import vigil_pdf
        except ImportError as error:
            self.skipTest(str(error))

        cases = (("fr", "fr", "fr"), ("fr", "en", "en"), ("en", "fr", "fr"),
                 ("en", "en", "en"), ("fr", "auto", "fr"), ("en", "auto", "en"))
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            source = data / "image.json"
            source.write_text('{"total_files": 0}')
            for interface, configured, expected in cases:
                with self.subTest(interface=interface, configured=configured), patch.dict(
                        os.environ, {"VIGIL_DATA_DIR": directory, "VIGIL_LANG": interface}):
                    settings.set_report_language(configured)
                    result = vigil_pdf.build_report("images", source, "Commentaire", "Atlas", data,
                                                    comment=r"Validation du rapport \ proof")
                    document = PdfReader(result)
                    self.assertEqual(document.trailer["/Root"]["/Lang"], expected)
                    self.assertIn("Commentaire", document.pages[0].extract_text())
                    self.assertIn(r"Validation du rapport \ proof", document.pages[0].extract_text())
                    self.assertIn(vigil_pdf._EN_REPORTS["images"][0] if expected == "en"
                                  else vigil_pdf.REPORT_META["images"]["title"],
                                  document.pages[0].extract_text())
                    self.assertEqual(os.environ["VIGIL_LANG"], interface)

            with patch.dict(os.environ, {"VIGIL_DATA_DIR": directory, "VIGIL_LANG": "fr"}):
                with ThreadPoolExecutor(2) as pool:
                    reports = list(pool.map(lambda language: vigil_pdf.build_report(
                        "images", source, "Camille", "Atlas", data, report_language=language), ("en", "fr")))
                self.assertNotEqual(*reports)
                self.assertEqual([PdfReader(path).trailer["/Root"]["/Lang"] for path in reports], ["en", "fr"])
                self.assertEqual(os.environ["VIGIL_LANG"], "fr")

    def test_publisher_records_effective_language_used_by_pdf(self):
        try:
            from pypdf import PdfReader
            from scripts.pdf import vigil_pdf
        except ImportError as error:
            self.skipTest(str(error))
        from vigil.antivirus_reports import METADATA, publish_report

        with tempfile.TemporaryDirectory() as directory, patch.dict(
                os.environ, {"VIGIL_DATA_DIR": directory, "VIGIL_LANG": "fr"}):
            settings.set_report_language("fr")
            run = Path(directory) / "scan"
            run.mkdir()
            path, _ = publish_report(run, "Atlas", "2026-12-03T10:00:00+00:00", "Camille", "",
                                     vigil_pdf.build_antivirus_report, 2, 1, report_language="en")
            document = PdfReader(path)
            self.assertEqual(document.trailer["/Root"]["/Lang"], "en")
            content = " ".join(page.extract_text() for page in document.pages)
            self.assertIn("ClamAV script exit: 2", content)
            self.assertNotIn("Code du script ClamAV", content)
            self.assertEqual(json.loads((run / METADATA).read_text())["report_language"], "en")
            self.assertEqual(settings.get_report_language(), "fr")
            self.assertEqual(os.environ["VIGIL_LANG"], "fr")
