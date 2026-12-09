"""Shannon API-v2 pilot: reviewed isolated calculation, no public registration."""
import json
import math
import time

from . import module_sandbox
from .core import Manifest

MAX_SAMPLE = 64 * 1024**2
CHUNK = module_sandbox.MAX_INPUT
LABEL = {"fr": "Entropie de Shannon", "en": "Shannon entropy"}
UNIT = "bit/B"

MANIFEST = Manifest.model_validate({
    "schema_version": 2, "api_version": 2, "id": "entropy.shannon",
    "version": "2.0.0", "name": "Shannon", "category": "analysis",
    "dependencies": ["bwrap", "prlimit", "python3"],
    "capabilities": ["evidence.read", "results.write"],
    "contract": {
        "scopes": ["files", "evidence", "snapshot", "partition", "directory"], "progress": "items",
        "parameters": {"sample_bytes": {
            "type": "integer", "minimum": 0, "maximum": MAX_SAMPLE,
            "label": {"fr": "Octets échantillonnés (0 : intégral)", "en": "Sample bytes (0: full)"}}},
        "results": {"entropy": {"version": 1, "label": LABEL,
            "columns": ["state", "entropy", "sample_bytes", "file_bytes"],
            "fields": {
                "state": {"type": "text", "label": {"fr": "État", "en": "State"}},
                "entropy": {"type": "number", "minimum": 0, "maximum": 8,
                            "required": False, "label": LABEL, "unit": UNIT},
                "sample_bytes": {"type": "integer", "minimum": 0,
                                 "label": {"fr": "Octets lus", "en": "Bytes read"}},
                "file_bytes": {"type": "integer", "minimum": 0,
                               "label": {"fr": "Taille", "en": "Size"}},
            }}}
    }
})

# Only inert bytes are passed to this fixed worker. No user-provided code.
HISTOGRAM = r"""
import collections, json, sys
data = sys.stdin.buffer.read(1048577)
if len(data) > 1048576:
    raise ValueError("input limit")
counts = collections.Counter(data)
print(json.dumps([counts[i] for i in range(256)]))
"""


def histogram(data):
    counts = json.loads(module_sandbox._run_fixed(data, HISTOGRAM))
    if (not isinstance(counts, list) or len(counts) != 256
            or any(type(n) is not int or n < 0 or n > len(data) for n in counts)
            or sum(counts) != len(data)):
        raise ValueError("invalid isolated histogram response")
    return counts


STREAM_HISTOGRAM = r"""
import collections, json, sys
remaining = int(sys.argv[1])
counts = collections.Counter()
while remaining:
    block = sys.stdin.buffer.read(min(1048576, remaining))
    if not block:
        raise ValueError("truncated input")
    counts.update(block)
    remaining -= len(block)
if sys.stdin.buffer.read(1):
    raise ValueError("extra input")
print(json.dumps([counts[i] for i in range(256)]))
"""


def stream_histogram(read, total, deadline):
    counts = json.loads(module_sandbox._run_fixed_stream(read, total, STREAM_HISTOGRAM,
                                                        deadline=deadline))
    if (not isinstance(counts, list) or len(counts) != 256
            or any(type(n) is not int or n < 0 or n > total for n in counts)
            or sum(counts) != total):
        raise ValueError("invalid isolated histogram response")
    return counts


class ShannonPilot:
    """Bounded pilot adapter; a shared Core read allowance is mandatory."""
    def __init__(self, budget):
        from .module_inputs import ReadBudget
        if not isinstance(budget, ReadBudget):
            raise ValueError("shared read budget required")
        self.budget = budget

    def __call__(self, engine, item, parameters):
        if engine != "shannon_pilot":
            raise ValueError("unknown Shannon engine")
        sample = parameters.get("sample_bytes")
        if type(sample) is not int or not 0 <= sample <= MAX_SAMPLE:
            raise ValueError("invalid entropy sample size")
        if type(item.size) is not int or item.size < 0:
            raise ValueError("invalid file size")
        target = min(item.size, sample) if sample else item.size
        if target > self.budget.remaining:
            raise ValueError("entropy input exceeds remaining read budget")
        def read(count, offset):
            return self.budget.read(item.descriptor, count, offset)
        counts = stream_histogram(read, target, min(self.budget.deadline, time.monotonic()+300)) if target else [0]*256
        offset = target
        fields = {"state": "empty" if not target else "measured",
                  "sample_bytes": offset, "file_bytes": item.size}
        if target:
            fields["entropy"] = min(8.0, max(0.0, -sum(
                (count/target)*math.log2(count/target) for count in counts if count)))
        # Coverage is relative to the explicitly selected sample. File size
        # remains visible separately; an intentional sample is not a failure.
        return [{"schema_id": "entropy", "target": item.reference,
                 "kind": "measurement" if target else "observation",
                 "coverage": {"examined": offset, "total": target}, "fields": fields}]
