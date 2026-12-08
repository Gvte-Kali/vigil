"""Characterize legacy format-audit outputs until workflow coverage replaces them."""

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/analyse/vigil_format_audit.py"
SPEC = importlib.util.spec_from_file_location("legacy_format_audit", SCRIPT)
audit = importlib.util.module_from_spec(SPEC)
with patch("sys.path", sys.path.copy()):
    SPEC.loader.exec_module(audit)


class FormatAuditCharacterizationTest(unittest.TestCase):
    def test_entropy_conflates_read_error_empty_sample_and_constant_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            empty = root / "empty"
            empty.touch()
            constant = root / "constant"
            constant.write_bytes(b"X" * 256)
            uniform = root / "uniform"
            uniform.write_bytes(bytes(range(256)))

            self.assertEqual(audit.entropy_score(root / "missing"), 0.0)
            self.assertEqual(audit.entropy_score(empty), 0.0)
            self.assertEqual(audit.entropy_score(constant), 0.0)
            self.assertEqual(audit.entropy_score(uniform), 8.0)
            self.assertEqual(audit.compression_ratio(root / "missing"), 1.0)
            self.assertEqual(audit.compression_ratio(empty), 1.0)

    def test_binwalk_nonzero_exit_is_reported_as_available_without_findings(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = Path(directory) / "sample"
            sample.write_bytes(b"synthetic sample")
            with patch.object(audit.shutil, "which", return_value="/fixture/binwalk"):
                with patch.object(audit.subprocess, "run") as worker:
                    worker.return_value = subprocess.CompletedProcess(
                        ["binwalk"], 1, stdout="", stderr="fixture error"
                    )
                    self.assertEqual(audit.binwalk_scan(sample), (True, []))
                    worker.side_effect = subprocess.TimeoutExpired(["binwalk"], 60)
                    self.assertEqual(audit.binwalk_scan(sample), (False, []))
