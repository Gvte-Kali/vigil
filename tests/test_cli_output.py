import io
import json
import unittest
from unittest.mock import patch
from rich.console import Console
from typer.testing import CliRunner
from vigil.cli import app
from vigil.cli_output import render_result


class OutputTest(unittest.TestCase):
    def test_module_json_unchanged(self):
        runner = CliRunner()
        original = runner.invoke(app, ["modules", "list"])
        explicit = runner.invoke(app, ["--json", "modules", "list"])
        self.assertEqual(original.exit_code, 0, original.output)
        self.assertEqual(json.loads(original.output), json.loads(explicit.output))

    def test_module_table_is_readable(self):
        result = CliRunner().invoke(app, ["--format", "table", "modules", "list"])
        self.assertEqual(result.exit_code, 0, repr(result.exception))
        self.assertIn("Module catalog", result.output)
        self.assertIn("vigil.clamav", result.output)
        self.assertNotIn("schema_version", result.output)

    def test_forensic_hash_and_failed_check_are_visible(self):
        stream = io.StringIO()
        digest = "a" * 64
        render_result("evidence.verify", {"id": "test", "matches": False,
                      "expected_sha256": digest, "sha256": "b" * 64},
                      Console(file=stream, width=120, color_system=None))
        self.assertIn("Integrity mismatch", stream.getvalue())
        self.assertIn(digest, stream.getvalue())

    def test_terminal_control_is_escaped(self):
        stream = io.StringIO()
        render_result("error", {"error": "\\x1b[2J".replace("\\x1b", chr(27))},
                      Console(file=stream, color_system=None))
        self.assertNotIn(chr(27), stream.getvalue())

    def test_invalid_format(self):
        self.assertNotEqual(CliRunner().invoke(app, ["--format", "bad", "modules", "list"]).exit_code, 0)
