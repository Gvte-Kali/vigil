"""Publish a verified mount census to the investigation's source index."""

import json
import os
from collections import defaultdict
from uuid import uuid4
from pathlib import Path

from . import storage


MOUNT_FIELDS = ("mountpoint", "mount_id", "major_minor", "disk_sequence", "path", "disk",
                "capacity", "filesystem", "mount_mode", "block_mode", "disk_mode")


def mount_session():
    info = Path("/proc/self/ns/mnt").stat()
    boot_id = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    return f"{boot_id}:{info.st_dev}:{info.st_ino}"


def publish_census(state, case_id, operator, mounts, files, digest, status, *, artifact, recheck):
    """Record new source observations without inferring identity across mounts."""
    by_disk = defaultdict(list)
    partitions = {}
    seen_devices = set()
    for mount in mounts:
        target = os.fsencode(mount["mountpoint"])
        device = (mount["disk"], mount["disk_sequence"], mount["major_minor"])
        if target in partitions or device in seen_devices:
            raise ValueError("ambiguous census partition")
        seen_devices.add(device)
        partitions[target] = (uuid4().hex, [])
        by_disk[device[:2]].append((target, mount))
    if not partitions:
        raise ValueError("census has no verified mount")

    for path, size, mime in files:
        parent = path.rpartition(b"/")[0]
        while parent and parent not in partitions:
            parent = parent.rpartition(b"/")[0]
        if parent not in partitions:
            raise ValueError("census path belongs to no verified mount")
        partitions[parent][1].append((path[len(parent) + 1:], size, mime))

    captured_at = storage.utc_now()
    session = mount_session()
    published = []
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        for disk_mounts in by_disk.values():
            source_id, snapshot_id = uuid4().hex, uuid4().hex
            source_key = (case_id, source_id)
            snapshot_key = (*source_key, snapshot_id)
            connection.execute("INSERT INTO sources VALUES (?, ?, 'block', ?)", (*source_key, captured_at))
            connection.execute(
                "INSERT INTO index_snapshots VALUES (?, ?, ?, 2, ?, ?, ?)",
                (*snapshot_key, status, captured_at, digest),
            )
            for target, mount in disk_mounts:
                partition_id, entries = partitions[target]
                connection.execute(
                    """INSERT INTO source_partitions
                       (case_id, source_id, id, byte_length, filesystem_type)
                       VALUES (?, ?, ?, ?, ?)""",
                    (*source_key, partition_id, mount["capacity"], mount["filesystem"]),
                )
                connection.execute("INSERT INTO index_snapshot_partitions VALUES (?, ?, ?, ?)",
                                   (*snapshot_key, partition_id))
                if mount.get("unique_mount_id") is not None and all(field in mount for field in MOUNT_FIELDS):
                    context = {field: mount[field] for field in (*MOUNT_FIELDS, "unique_mount_id")}
                    connection.execute("INSERT INTO local_index_mounts VALUES (?, ?, ?, ?, ?, ?)",
                                       (*snapshot_key, partition_id, session, json.dumps(context)))

                connection.executemany("INSERT INTO indexed_files VALUES (?, ?, ?, ?, ?, ?, ?)", (
                    (*snapshot_key, partition_id, path, size, mime) for path, size, mime in entries
                ))
            published.append({"source_id": source_id, "snapshot_id": snapshot_id})
        recheck(mounts)
        storage.audit(connection, operator, case_id, "source.census", {
            "snapshots": published, "inventory": artifact, "inventory_sha256": digest, "status": status,
        })


def list_snapshots(state, case_id, *, include_copies=True):
    """List a case's persisted inventories independently of attached media."""
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        return [dict(row) for row in connection.execute(
            """SELECT source_id, id AS snapshot_id, format_version, status,
                      created_at, inventory_sha256
               FROM index_snapshots s
               WHERE case_id = ? AND (? OR EXISTS (
                   SELECT 1 FROM sources
                   WHERE case_id = s.case_id AND id = s.source_id AND kind <> 'evidence_copy'
               ))
               ORDER BY created_at DESC, source_id, id""", (case_id, include_copies),
        )]


def list_indexed_files(state, case_id, source_id, snapshot_id, *, limit=100, offset=0, min_size=None, max_size=None):
    """Read one page of records with bytes preserved and scope enforced."""
    if not 1 <= limit <= 1000 or not 0 <= offset < 2**63:
        raise ValueError("invalid indexed file page")
    if any(value is not None and not 0 <= value < 2**63 for value in (min_size, max_size)):
        raise ValueError("invalid size limit")
    if min_size is not None and max_size is not None and min_size > max_size:
        raise ValueError("minimum size exceeds maximum size")
    filters, bounds = [], []
    for operator, value in ((">=", min_size), ("<=", max_size)):
        if value is not None:
            filters.append(f"AND size {operator} ?")
            bounds.append(value)
    size_filter = " ".join(filters)
    key = (case_id, source_id, snapshot_id)
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        if connection.execute(
            "SELECT 1 FROM index_snapshots WHERE case_id = ? AND source_id = ? AND id = ?", key,
        ).fetchone() is None:
            raise ValueError("unknown index snapshot in this case")
        return [dict(row) for row in connection.execute(
            f"""SELECT partition_id, relative_path, size, mime_type FROM indexed_files
               WHERE case_id = ? AND source_id = ? AND snapshot_id = ? {size_filter}
               ORDER BY partition_id, relative_path
               LIMIT ? OFFSET ?""", (*key, *bounds, limit, offset),
        )]
