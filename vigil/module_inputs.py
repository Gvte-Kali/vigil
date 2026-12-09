"""Resolve case-owned inputs without trusting paths supplied by engines."""
import base64
import hashlib
import json
import os
import re
import stat
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from . import device_manager, evidence_layout, inspection, source_index, storage, workflows

ID = re.compile(r"[0-9a-f]{32}")
HEX = re.compile(r"[0-9a-f]{64}")
CHUNK = 1024**2


def check_id(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError("invalid input identifier")


def check_path(raw):
    if (not isinstance(raw, bytes) or len(raw) > 16384 or b"\0" in raw
            or any(part in (b"", b".", b"..") for part in raw.split(b"/"))):
        raise ValueError("invalid relative input path")


@dataclass
class ReadBudget:
    """Shared Core-owned byte allowance; charge before each read."""
    remaining: int
    deadline: float

    def read(self, descriptor, count, offset):
        if time.monotonic() >= self.deadline:
            raise TimeoutError("input read deadline exceeded")
        if type(count) is not int or count < 0 or count > self.remaining:
            raise ValueError("cumulative read budget exceeded")
        self.remaining -= count
        block = os.pread(descriptor, count, offset)
        if time.monotonic() >= self.deadline:
            raise TimeoutError("input read deadline exceeded")
        return block


@dataclass(frozen=True)
class ResolvedInput:
    reference: str
    size: int
    descriptor: int
    identity: str


def identity(parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True).encode()).hexdigest()


@contextmanager
def open_indexed_input(state, case_id, source_id, snapshot_id, partition_id, relative_path):
    """Hold a device lease and verified read-only file descriptor for one input.

    The caller must not publish a completed result before this context exits.
    The identity describes this exact local inventory and file, not all mounts
    of a device or identical content on different devices.
    """
    for value in (case_id, source_id, snapshot_id, partition_id):
        check_id(value)
    check_path(relative_path)
    key = case_id, source_id, snapshot_id, partition_id
    with device_manager.device_lease(shared=True):
        session = source_index.mount_session()
        with storage.database(state) as connection:
            storage.require_active_case(connection, case_id)
            row = connection.execute(
                """SELECT f.size, s.inventory_sha256, s.status, m.context
                   FROM indexed_files f JOIN index_snapshots s
                     ON s.case_id=f.case_id AND s.source_id=f.source_id AND s.id=f.snapshot_id
                   JOIN sources src ON src.case_id=f.case_id AND src.id=f.source_id
                   JOIN local_index_mounts m ON m.case_id=f.case_id AND m.source_id=f.source_id
                     AND m.snapshot_id=f.snapshot_id AND m.partition_id=f.partition_id
                   WHERE f.case_id=? AND f.source_id=? AND f.snapshot_id=? AND f.partition_id=?
                     AND f.relative_path=? AND m.session=? AND src.kind='block'""",
                (*key, relative_path, session),
            ).fetchone()
            if (row is None or row["status"] not in ("complete", "partial")
                    or row["size"] is None or not HEX.fullmatch(row["inventory_sha256"] or "")):
                raise ValueError("no verified local input binding")
            context = json.loads(row["context"])
            size = row["size"]
            digest = row["inventory_sha256"]
        root, mount_id = workflows.live_mount(context)
        path = root / os.fsdecode(relative_path)
        with inspection.open_evidence_path(path, root, mount_id) as held:
            unique = context.get("unique_mount_id")
            if unique is None or inspection.unique_mount_id(held) != unique:
                raise ValueError("input mount instance changed")
            fd = os.open(f"/proc/self/fd/{held}", os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK)
            try:
                before = os.fstat(fd)
                if (not stat.S_ISREG(before.st_mode) or before.st_size != size
                        or not os.fstatvfs(fd).f_flag & os.ST_RDONLY
                        or inspection.unique_mount_id(fd) != unique):
                    raise ValueError("input size or read-only mount differs from inventory")
                fingerprint = storage.file_identity(before)
                token = identity(["indexed-v1", *key, digest, session, unique,
                                  base64.b64encode(relative_path).decode(), fingerprint])
                yield ResolvedInput(token, size, fd, token)
                workflows.live_mount(context)
                if (storage.file_identity(os.fstat(fd)) != fingerprint
                        or inspection.unique_mount_id(fd) != unique):
                    raise ValueError("input changed during analysis")
                with inspection.open_evidence_path(path, root, mount_id) as current:
                    if (inspection.unique_mount_id(current) != unique
                            or storage.file_identity(os.fstat(current)) != fingerprint):
                        raise ValueError("input path changed during analysis")
            finally:
                os.close(fd)


@contextmanager
def open_copy_input(state, case_id, evidence_id, *, max_bytes, budget=None):
    """Hash a registered immutable copy before and after use, on the same fd."""
    check_id(case_id)
    check_id(evidence_id)
    if type(max_bytes) is not int or not 0 <= max_bytes < 2**63:
        raise ValueError("invalid input byte budget")
    with device_manager.device_lease(shared=True):
        with storage.database(state) as connection:
            storage.require_active_case(connection, case_id)
            row = connection.execute(
                """SELECT e.size,e.sha256,c.relative_path FROM evidence e LEFT JOIN evidence_copies c
                   ON c.evidence_id=e.id AND c.case_id=e.case_id
                   WHERE e.case_id=? AND e.id=?""", (case_id,evidence_id),
            ).fetchone()
            if row is None:
                raise ValueError("unknown evidence in this case")
            size, digest = row["size"], row["sha256"]
            if not HEX.fullmatch(digest or "") or not 0 <= size <= max_bytes:
                raise ValueError("evidence exceeds budget or has invalid fingerprint")
            custody = storage.case_storage_directory(state, case_id, connection=connection)
            relative = row["relative_path"] or evidence_layout.legacy_path(evidence_id)
        with evidence_layout.copy_parent(custody, relative) as (parent, name):
            fd = os.open(name, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            try:
                before = os.fstat(fd)
                if (not stat.S_ISREG(before.st_mode) or stat.S_IMODE(before.st_mode) != 0o400
                        or before.st_size != size):
                    raise ValueError("invalid read-only evidence copy")
                fingerprint = storage.file_identity(before)

                read = budget.read if budget is not None else os.pread

                def verify():
                    sha = hashlib.sha256()
                    offset = 0
                    while offset < size:
                        block = read(fd, min(CHUNK, size-offset), offset)
                        if not block:
                            raise ValueError("evidence copy ended early")
                        sha.update(block)
                        offset += len(block)
                    if (sha.hexdigest() != digest
                            or storage.file_identity(os.fstat(fd)) != fingerprint
                            or storage.file_identity(os.stat(name, dir_fd=parent, follow_symlinks=False)) != fingerprint):
                        raise ValueError("evidence copy failed integrity check")

                verify()
                token = identity(["copy-v1", case_id, evidence_id, digest, size])
                yield ResolvedInput(token, size, fd, token)
                verify()
            finally:
                os.close(fd)
