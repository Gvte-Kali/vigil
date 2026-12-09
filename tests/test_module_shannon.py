import collections
import json
import math
import os
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from vigil import module_shannon, module_sandbox, module_inputs
from vigil.module_contract import Finding


class ShannonPilotTest(unittest.TestCase):
    def test_histogram_rejects_malformed_worker_response(self):
        for counts in ([True]*256, [0]*256, [1], [-1]+[0]*255, {}):
            with patch.object(module_sandbox, "_run_fixed", return_value=json.dumps(counts).encode()):
                with self.assertRaisesRegex(ValueError, "invalid isolated histogram"):
                    module_shannon.histogram(b"x")

    def test_entropy_and_empty_and_explicit_sample(self):
        def counts(read, total, deadline):
            counter = collections.Counter()
            offset = 0
            while offset < total:
                block = read(min(127, total-offset), offset)
                counter.update(block)
                offset += len(block)
            return [counter[i] for i in range(256)]
        with tempfile.TemporaryFile() as stream:
            budget = module_inputs.ReadBudget(100000, time.monotonic()+60)
            pilot = module_shannon.ShannonPilot(budget)
            with patch.object(module_shannon, "stream_histogram", side_effect=counts):
                for data, sample, expected, examined in (
                    (b"", 0, None, 0), (b"x"*512, 0, 0, 512),
                    (bytes(range(256))*2, 0, 8, 512),
                    (bytes(range(256))*2, 256, 8, 256),
                    (b"ab"*100, 0, 1, 200),
                ):
                    stream.seek(0)
                    stream.truncate()
                    stream.write(data)
                    stream.flush()
                    item = SimpleNamespace(size=len(data), descriptor=stream.fileno(), reference="fixture")
                    finding, = pilot("shannon_pilot", item, {"sample_bytes": sample})
                    Finding.model_validate(finding).validate_for(module_shannon.MANIFEST.contract)
                    self.assertEqual(finding["fields"].get("entropy"), expected)
                    self.assertEqual(finding["coverage"], {"examined": examined, "total": examined})
                    self.assertEqual(finding["fields"]["file_bytes"], len(data))
                    self.assertEqual(finding["fields"]["state"], "empty" if not data else "measured")
                with patch.object(module_shannon, "CHUNK", 127):
                    stream.seek(0)
                    stream.truncate()
                    stream.write(bytes(range(256))*2)
                    stream.flush()
                    item = SimpleNamespace(size=512, descriptor=stream.fileno(), reference="fixture")
                    finding, = pilot("shannon_pilot", item, {"sample_bytes": 0})
                    self.assertAlmostEqual(finding["fields"]["entropy"], 8)
            with self.assertRaisesRegex(ValueError, "remaining read budget"):
                pilot("shannon_pilot", SimpleNamespace(size=module_shannon.MAX_SAMPLE+1),
                      {"sample_bytes": 0})

    def test_real_fixed_worker_math_without_namespace(self):
        # Exercise the fixed worker program only; physical confinement has
        # its own separate acceptance recipe.
        import subprocess
        import sys
        data = bytes(range(256))*3
        result = subprocess.run([sys.executable, "-I", "-B", "-c", module_shannon.HISTOGRAM],
                                input=data, capture_output=True, timeout=5, check=True)
        self.assertEqual(json.loads(result.stdout), [3]*256)


    def test_entropy_unit_respects_scalar_contract(self):
        field = module_shannon.MANIFEST.contract.results["entropy"].fields["entropy"]
        self.assertEqual(field.unit, "bit/B")
        self.assertEqual(field.label.fr, "Entropie de Shannon")
        self.assertEqual(field.label.en, "Shannon entropy")


    def test_stream_full_read_beyond_64_mib_is_not_truncated(self):
        total = 65 * 1024**2
        budget = module_inputs.ReadBudget(total, time.monotonic()+60)
        pilot = module_shannon.ShannonPilot(budget)
        def synthetic_worker(read, count, deadline):
            self.assertEqual(count, total)
            return [count] + [0]*255
        with patch.object(module_shannon, "stream_histogram", side_effect=synthetic_worker) as launch:
            result, = pilot("shannon_pilot", SimpleNamespace(size=total, descriptor=-1, reference="large"),
                            {"sample_bytes": 0})
            self.assertEqual(launch.call_count, 1)
        self.assertEqual(result["coverage"], {"examined": total, "total": total})
        self.assertEqual(result["fields"]["entropy"], 0)

    def test_real_stream_worker_and_transport(self):
        import subprocess
        import sys
        data = bytes(range(256))*8193
        requests = []
        def read(count, offset):
            requests.append(count)
            return data[offset:offset+count]
        with subprocess.Popen([sys.executable, "-I", "-B", "-c",
                               module_shannon.STREAM_HISTOGRAM, str(len(data))],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as proc:
            try:
                output = module_sandbox.bounded_stream_exchange(proc, read, len(data), time.monotonic()+15)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        self.assertEqual(json.loads(output), [8193]*256)
        self.assertGreater(len(requests), 1)
        self.assertLessEqual(max(requests), module_sandbox.MAX_INPUT)

    def test_stream_truncation_and_invalid_response(self):
        import subprocess
        import sys
        with subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.buffer.read()"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as proc:
            try:
                with self.assertRaisesRegex(ValueError, "truncated"):
                    module_sandbox.bounded_stream_exchange(proc, lambda count, offset: b"", 3,
                                                           time.monotonic()+5)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        with patch.object(module_sandbox, "_run_fixed_stream", return_value=b"[]"):
            with self.assertRaisesRegex(ValueError, "invalid isolated histogram"):
                module_shannon.stream_histogram(None, 3, time.monotonic()+5)
