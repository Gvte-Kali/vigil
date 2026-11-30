import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from vigil import av_enrichment as av

class WorkerRegression(unittest.TestCase):
    def test_isolated_script_imports(self):
        result = subprocess.run([sys.executable, "-I", str(Path(av.__file__).resolve()), "--help"], capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_fake_pdf_not_sent_to_parser(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "fake.pdf").write_bytes(b"not a PDF")
            with patch.object(av, "compile_yara_snapshot", return_value=(None, "test", None)), patch.object(av, "pdfid_scan") as parser:
                result = av.run_scan([root], "standard")
            parser.assert_not_called()
            self.assertTrue(any(f["code"] == "mismatch" for f in result["findings"]))

if __name__ == "__main__":
    unittest.main()
