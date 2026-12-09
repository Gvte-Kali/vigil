"""Explicit Shannon pilot entry points; no public CLI/GUI registration.

Only case-owned evidence IDs and indexed file keys are accepted. References
identify the requested objects; the separate verified identity attests the
specific local input actually examined. Imported references never grant reads.
"""
import base64
import hashlib
import time
from contextlib import contextmanager
from dataclasses import replace
from itertools import islice

from . import module_inputs, module_shannon, module_supervisor, storage
from .module_catalogue import Approval, Catalogue, manifest_digest

MAX_READ = 1024**3
MAX_SECONDS = 300


def _bounded(items):
    items = list(islice(items, 257))
    if not 1 <= len(items) <= 256:
        raise ValueError("pilot requires 1 to 256 inputs")
    return items


def _execute(state, case_id, operator, kind, targets, resolve, sample_bytes, budget):
    manifest = module_shannon.MANIFEST
    catalogue = Catalogue([Approval(manifest.id, manifest.version, manifest_digest(manifest),
                                    "shannon_pilot", frozenset(manifest.capabilities))])
    provenance = {"method": "shannon_stream_v2",
                  "signatures": {"worker": hashlib.sha256(module_shannon.STREAM_HISTOGRAM.encode()).hexdigest()}}
    return module_supervisor.execute(
        state, case_id, operator, manifest, {"kind": kind, "references": list(targets)},
        {"sample_bytes": sample_bytes}, provenance, catalogue=catalogue,
        resolve=resolve, dispatch=module_shannon.ShannonPilot(budget))


def _budget(max_read):
    if type(max_read) is not int or not 1 <= max_read <= MAX_READ:
        raise ValueError("invalid pilot read budget")
    return module_inputs.ReadBudget(max_read, time.monotonic()+MAX_SECONDS)


def run_copies(state, case_id, operator, evidence_ids, *, sample_bytes, max_read=MAX_READ):
    module_inputs.check_id(case_id)
    budget = _budget(max_read)
    targets = {}
    for evidence_id in _bounded(evidence_ids):
        module_inputs.check_id(evidence_id)
        reference = module_inputs.identity(["copy-reference-v1", case_id, evidence_id])
        if reference in targets:
            raise ValueError("duplicate evidence input")
        targets[reference] = evidence_id

    @contextmanager
    def resolve(reference):
        with module_inputs.open_copy_input(state, case_id, targets[reference],
                                           max_bytes=max_read, budget=budget) as item:
            yield replace(item, reference=reference)

    return _execute(state, case_id, operator, "evidence", targets, resolve, sample_bytes, budget)


def run_indexed(state, case_id, operator, source_id, snapshot_id, files, *,
                sample_bytes, max_read=MAX_READ):
    for identifier in (case_id, source_id, snapshot_id):
        module_inputs.check_id(identifier)
    budget = _budget(max_read)
    targets = {}
    for partition_id, relative_path in _bounded(files):
        module_inputs.check_id(partition_id)
        module_inputs.check_path(relative_path)
        reference = module_inputs.identity(["indexed-reference-v1", case_id, source_id,
                                            snapshot_id, partition_id,
                                            base64.b64encode(relative_path).decode()])
        if reference in targets:
            raise ValueError("duplicate indexed input")
        targets[reference] = (partition_id, relative_path)

    @contextmanager
    def resolve(reference):
        with module_inputs.open_indexed_input(state, case_id, source_id, snapshot_id,
                                              *targets[reference]) as item:
            yield replace(item, reference=reference)

    return _execute(state, case_id, operator, "files", targets, resolve, sample_bytes, budget)
