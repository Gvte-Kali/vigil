"""Non-privileged checks for compact English CLI help."""
import unittest
from typer.main import get_command
from typer.core import TyperGroup
from typer.testing import CliRunner
from vigil.cli import app


def paths(group, prefix=()):
    yield prefix
    if isinstance(group, TyperGroup):
        for name, child in group.commands.items():
            if child is not None and not child.hidden:
                yield from paths(child, prefix + (name,))


class CompactHelpTest(unittest.TestCase):
    def test_all_commands_have_both_help_flags(self):
        runner = CliRunner()
        for path in paths(get_command(app)):
            for flag in ("-h", "--help"):
                with self.subTest(path=path, flag=flag):
                    result = runner.invoke(app, [*path, flag], terminal_width=80)
                    self.assertEqual(result.exit_code, 0, repr(result.exception))
                    self.assertIn("Usage:", result.output)
                    self.assertIn("╭", result.output)
                    self.assertNotIn("Gérer", result.output)
                    if path and not isinstance(self.resolve(path), TyperGroup):
                        self.assertIn("Example:", result.output)

    def resolve(self, path):
        cmd = get_command(app)
        for name in path:
            cmd = cmd.commands[name]
        return cmd

    def test_tree_matches_live_registry(self):
        result = CliRunner().invoke(app, ["tree"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertTrue(result.output.startswith("vigil\n"))
        for path in paths(get_command(app)):
            if path:
                self.assertIn(path[-1], result.output)

    def test_leaf_arguments_and_options(self):
        result = CliRunner().invoke(app, ["antivirus", "yara", "import", "-h"])
        for text in ("Arguments:", "PATH", "Input file or directory path", "--profile", "standard", "deep"):
            self.assertIn(text, result.output)

    def test_narrow_help_wraps(self):
        for width in (48, 60, 80):
            result = CliRunner().invoke(app, ["devices", "mount", "-h"], terminal_width=width)
            self.assertEqual(result.exit_code, 0, repr(result.exception))
            self.assertIn("--confirm-write", result.output)
            self.assertTrue(all(len(line) <= width for line in result.output.splitlines()), result.output)

    def test_root_is_compact(self):
        result = CliRunner().invoke(app, ["-h"], terminal_width=80)
        for text in ("Interfaces:", "Investigation:", "System:", "Options:"):
            self.assertIn(text, result.output)
        self.assertLess(len(result.output.splitlines()), 40)
