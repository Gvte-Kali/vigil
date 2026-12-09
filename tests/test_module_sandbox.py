import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from vigil import module_sandbox as sandbox


class ModuleSandboxTest(unittest.TestCase):
    def test_command_does_not_expose_host_root_or_home(self):
        args = sandbox.sandbox_command("/usr/bin/bwrap")
        self.assertIn("--unshare-all", args)
        self.assertIn("--die-with-parent", args)
        self.assertIn("--clearenv", args)
        self.assertIn("--cap-drop", args)
        for index, value in enumerate(args):
            if value == "--ro-bind":
                self.assertIn(args[index+1], ("/usr", "/bin", "/lib", "/lib64", "/lib32"))
                self.assertEqual(args[index+1], args[index+2])
        self.assertNotIn("--bind", args)
        self.assertNotIn("--share-net", args)

    def test_missing_bwrap_fails_closed(self):
        with patch.object(sandbox.os, "geteuid", return_value=1000), \
             patch.object(sandbox.shutil, "which", return_value=None), \
             patch.object(sandbox.subprocess, "Popen") as launch:
            with self.assertRaisesRegex(ValueError, "unavailable"):
                sandbox.run_probe(b"fixture", "/private")
            launch.assert_not_called()

    def test_root_and_input_budget_refused(self):
        with patch.object(sandbox.os, "geteuid", return_value=0):
            with self.assertRaisesRegex(ValueError, "without root"):
                sandbox.run_probe(b"fixture", "/private")
        with self.assertRaisesRegex(ValueError, "budget"):
            sandbox.run_probe(b"x" * (sandbox.MAX_INPUT+1), "/private")

    def exchange(self, code, data=b"", timeout=15):
        # Test pipe transport only, not confinement. These are fixed synthetic
        # child processes and are always killed/reaped by the fixture.
        with subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                with patch.object(sandbox, "TIMEOUT", timeout):
                    return sandbox.bounded_exchange(proc, data)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()

    def test_bounded_transport(self):
        data = b"x" * 100000
        self.assertEqual(self.exchange("import sys; print(len(sys.stdin.buffer.read()))", data), b"100000\n")
        with self.assertRaisesRegex(ValueError, "output limit"):
            self.exchange("import sys; sys.stdout.buffer.write(b'x'*100000)")
        with self.assertRaises(TimeoutError):
            self.exchange("import time; time.sleep(2)", timeout=0.1)
        with self.assertRaisesRegex(ValueError, "sandbox failed"):
            self.exchange("raise SystemExit(4)")
