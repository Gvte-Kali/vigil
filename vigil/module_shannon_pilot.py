"""Explicit Shannon pilot entry points; no public CLI/GUI registration.

Only case-owned evidence IDs and indexed file keys are accepted. References
identify the requested objects; the separate verified identity attests the
specific local input actually examined. Imported references never grant reads.
"""
import base64
import hashlib
import json
import time
from contextlib import contextmanager
from dataclasses import replace
from itertools import islice

from . import module_inputs, module_shannon, module_supervisor, storage, workflows, device_manager, module_store, source_index, module_inventory
from .module_catalogue import Approval, Catalogue, manifest_digest

MAX_READ = 1024**3
MAX_SECONDS = 300


def _bounded(items):
    items = list(islice(items, 257))
    if not 1 <= len(items) <= 256:
        raise ValueError("pilot requires 1 to 256 inputs")
    return items


def _execute(state, case_id, operator, kind, targets, resolve, sample_bytes, budget, input_context, inventory_partial=False):
    manifest = module_shannon.MANIFEST
    catalogue = Catalogue([Approval(manifest.id, manifest.version, manifest_digest(manifest),
                                    "shannon_pilot", frozenset(manifest.capabilities))])
    provenance = {"method": "shannon_stream_v2",
                  "signatures": {"worker": hashlib.sha256(module_shannon.STREAM_HISTOGRAM.encode()).hexdigest()}}
    return module_supervisor.execute(
        state, case_id, operator, manifest, {"kind": kind, "references": list(targets)},
        {"sample_bytes": sample_bytes}, provenance, catalogue=catalogue,
        resolve=resolve, dispatch=module_shannon.ShannonPilot(budget),
        input_context=input_context, inventory_partial=inventory_partial)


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

    context = {ref: {"kind": "evidence", "evidence_id": eid} for ref, eid in targets.items()}
    return _execute(state, case_id, operator, "evidence", targets, resolve, sample_bytes, budget, context)


def run_indexed(state, case_id, operator, source_id, snapshot_id, files, *,
                sample_bytes, max_read=MAX_READ, inventory_partial=False):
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

    context = {ref: {"kind": "indexed", "source_id": source_id, "snapshot_id": snapshot_id,
                     "partition_id": partition, "path_base64": base64.b64encode(path).decode()}
               for ref, (partition, path) in targets.items()}
    return _execute(state, case_id, operator, "files", targets, resolve, sample_bytes, budget,
                    context, inventory_partial)


def run_inventory(state, case_id, operator, source_id, snapshot_id, *, sample_bytes,
                  partition=None, prefix=None, max_read=MAX_READ):
    """Select all files in a bounded saved inventory, partition or directory.

    Refuse oversized scopes explicitly; empty scopes get a persisted run
    only when the saved inventory has a verified live binding.
    """
    for identifier in (case_id, source_id, snapshot_id):
        module_inputs.check_id(identifier)
    if partition is not None:
        module_inputs.check_id(partition)
    if prefix is not None:
        module_inputs.check_path(prefix)
    with device_manager.device_lease(shared=True):
        with storage.database(state) as connection:
            storage.require_active_case(connection, case_id)
            files, coverage = workflows.select_files(connection, (case_id, source_id, snapshot_id),
                                                     partition=partition, prefix=prefix, paths=())
            selected = _bounded((row["partition_id"], row["relative_path"]) for row in files) if files else []
            if not selected:
                contexts = [json.loads(row[0]) for row in connection.execute(
                    """SELECT context FROM local_index_mounts WHERE case_id=? AND source_id=?
                       AND snapshot_id=? AND session=? AND (? IS NULL OR partition_id=?)""",
                    (case_id, source_id, snapshot_id, source_index.mount_session(), partition, partition))]
                if not contexts:
                    raise ValueError("no live mount binding for empty inventory")
                expected = connection.execute(
                    """SELECT COUNT(*) FROM index_snapshot_partitions WHERE case_id=? AND source_id=?
                       AND snapshot_id=? AND (? IS NULL OR partition_id=?)""",
                    (case_id, source_id, snapshot_id, partition, partition)).fetchone()[0]
                if len(contexts) != expected:
                    raise ValueError("incomplete live mount binding for empty inventory")
        if not selected:
            for context in contexts:
                workflows.live_mount(context)
            return _empty_inventory(state, case_id, operator, source_id, snapshot_id,
                                    partition, prefix, coverage, sample_bytes, max_read)
        return run_indexed(state, case_id, operator, source_id, snapshot_id, selected,
                           sample_bytes=sample_bytes, max_read=max_read,
                           inventory_partial=coverage == "partial")


def _empty_inventory(state, case_id, operator, source_id, snapshot_id, partition,
                     prefix, coverage, sample_bytes, max_read):
    """Record a zero-file selection, not a zero-entropy measurement."""
    _budget(max_read)
    manifest = module_shannon.MANIFEST
    catalogue = Catalogue([Approval(manifest.id, manifest.version, manifest_digest(manifest),
                                    "shannon_pilot", frozenset(manifest.capabilities))])
    catalogue.require_approved(manifest)
    kind = "directory" if prefix is not None else "partition" if partition is not None else "snapshot"
    context = {"kind": "empty_selection", "source_id": source_id, "snapshot_id": snapshot_id,
               "partition_id": partition, "prefix_base64": base64.b64encode(prefix).decode() if prefix is not None else None,
               "inventory_status": coverage}
    reference = module_inputs.identity(["empty-selection-v1", case_id, context])
    run = module_store.start_run(state, case_id, operator, manifest,
        {"kind": kind, "references": [reference]}, {"sample_bytes": sample_bytes},
        {"method": "shannon_stream_v2"}, input_context={reference: context})
    status = "completed" if coverage == "complete" else "partial"
    diagnostic = "no indexed files in selected scope" if status == "completed" else "inventory incomplete; no indexed files"
    module_store.finish_run(state, case_id, run, operator, status, diagnostic=diagnostic)
    return {"id": run, "state": status, "diagnostic": diagnostic}


def run_large_inventory(state, case_id, operator, source_id, snapshot_id, *, sample_bytes,
                        partition=None, prefix=None, max_read=MAX_READ):
    """Analyze a nonempty saved inventory in one normalized pilot run.

    Selection and registry freezing share one transaction. File bytes are
    opened only later by the verified live resolver. Empty inventories use
    the existing run_inventory entry point.
    """
    for identifier in (case_id, source_id, snapshot_id):
        module_inputs.check_id(identifier)
    if partition is not None:
        module_inputs.check_id(partition)
    if prefix is not None:
        module_inputs.check_path(prefix)
    budget = _budget(max_read)
    manifest = module_shannon.MANIFEST
    catalogue = Catalogue([Approval(manifest.id, manifest.version, manifest_digest(manifest),
                                    "shannon_pilot", frozenset(manifest.capabilities))])
    provenance = {"method": "shannon_stream_v2",
                  "signatures": {"worker": hashlib.sha256(module_shannon.STREAM_HISTOGRAM.encode()).hexdigest()}}
    kind = "directory" if prefix is not None else "partition" if partition is not None else "snapshot"

    def snapshot_status(connection):
        row = connection.execute(
            "SELECT status FROM index_snapshots WHERE case_id=? AND source_id=? AND id=?",
            (case_id, source_id, snapshot_id)).fetchone()
        if row is None or row[0] not in ("complete", "partial"):
            raise ValueError("no usable index snapshot in this case")
        return row[0]

    def reference_for(part, path):
        return module_inputs.identity(["indexed-reference-v1", case_id, source_id,
                                       snapshot_id, part, base64.b64encode(path).decode()])

    with device_manager.device_lease(shared=True):
        with storage.database(state) as connection:
            storage.require_active_case(connection, case_id)
            coverage = snapshot_status(connection)

        def entries(connection):
            if snapshot_status(connection) != coverage:
                raise ValueError("inventory status changed before freeze")
            for page in module_inventory.pages(connection, case_id, source_id, snapshot_id,
                                               partition=partition, prefix=prefix):
                for row in page:
                    if time.monotonic() >= budget.deadline:
                        raise TimeoutError("inventory selection deadline exceeded")
                    part, path = row["partition_id"], row["relative_path"]
                    module_inputs.check_id(part)
                    module_inputs.check_path(path)
                    yield reference_for(part, path), {
                        "kind": "indexed", "source_id": source_id, "snapshot_id": snapshot_id,
                        "partition_id": part, "path_base64": base64.b64encode(path).decode(),
                        "inventory_status": coverage,
                    }

        @contextmanager
        def resolve(reference, context):
            if (context.get("kind") != "indexed" or context.get("source_id") != source_id
                    or context.get("snapshot_id") != snapshot_id or context.get("inventory_status") != coverage):
                raise ValueError("frozen input differs from selected inventory")
            part = context["partition_id"]
            path = base64.b64decode(context["path_base64"], validate=True)
            module_inputs.check_id(part)
            module_inputs.check_path(path)
            if (reference != reference_for(part, path)
                    or (partition is not None and partition != part)
                    or (prefix is not None and not path.startswith(prefix+b"/"))):
                raise ValueError("frozen input differs from selected scope")
            with module_inputs.open_indexed_input(state, case_id, source_id, snapshot_id, part, path) as item:
                yield replace(item, reference=reference)

        return module_supervisor.execute_registry(
            state, case_id, operator, manifest, kind, {"sample_bytes": sample_bytes}, provenance,
            catalogue=catalogue, entries=entries, resolve=resolve,
            dispatch=module_shannon.ShannonPilot(budget), inventory_partial=coverage == "partial",
            deadline=budget.deadline)
