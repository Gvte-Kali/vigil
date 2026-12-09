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
        def counts(data):
            counter = collections.Counter(data)
            return [counter[i] for i in range(256)]
        with tempfile.TemporaryFile() as stream:
            budget = module_inputs.ReadBudget(100000, time.monotonic()+60)
            pilot = module_shannon.ShannonPilot(budget)
            with patch.object(module_shannon, "histogram", side_effect=counts):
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
            with self.assertRaisesRegex(ValueError, "full read exceeds"):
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
