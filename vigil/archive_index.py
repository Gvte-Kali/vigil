"""Portable, case-scoped representation of the persisted source index."""

import base64
import binascii
import json
import re
import sqlite3
from datetime import datetime

from . import storage


# Column order follows the source-index schema, excluding the owning case.
TABLES = {
    "sources": ("id", "kind", "created_at"),
    "source_partitions": ("source_id", "id", "partition_number", "byte_offset", "byte_length",
                          "partition_uuid", "filesystem_type"),
    "index_snapshots": ("source_id", "id", "format_version", "status", "created_at", "inventory_sha256"),
    "index_snapshot_partitions": ("source_id", "snapshot_id", "partition_id"),
    "indexed_files": ("source_id", "snapshot_id", "partition_id", "relative_path", "size", "mime_type"),
}

WORKFLOW_TABLES = {
    "workflow_runs": ("id", "source_id", "snapshot_id", "engine", "engine_version", "operator",
                      "started_at", "ended_at", "status", "planned", "parameters", "diagnostic"),
    "workflow_findings": ("run_id", "source_id", "snapshot_id", "partition_id", "relative_path",
                          "state", "bytes_read", "value", "diagnostic"),
}


def archive_tables(with_workflows):
    return {**TABLES, **WORKFLOW_TABLES} if with_workflows else TABLES


ID_FIELDS = {"id", "source_id", "snapshot_id", "partition_id", "run_id"}
INTEGER_FIELDS = {"partition_number", "byte_offset", "byte_length", "format_version", "size", "engine_version", "planned", "bytes_read"}
OPTIONAL_FIELDS = {"partition_number", "byte_offset", "byte_length", "partition_uuid",
                   "filesystem_type", "inventory_sha256", "size", "mime_type", "ended_at", "diagnostic", "value"}


def export_index(connection, case_id, *, limit):
    graph = {}
    size = 0
    for table, columns in archive_tables(True).items():
        fields = ", ".join(columns)
        rows = connection.execute(
            f"SELECT {fields} FROM {table} WHERE case_id = ? ORDER BY {fields}", (case_id,),
        )
        graph[table] = []
        for row in rows:
            encoded = [
                base64.b64encode(value).decode("ascii") if column == "relative_path" else value
                for column, value in zip(columns, row)
            ]
            size += len(json.dumps(encoded, ensure_ascii=True, separators=(",", ":"))) + 1
            if size > limit:
                raise ValueError("source index exceeds archive manifest size limit")
            graph[table].append(encoded)
    if any(row[8] == "running" for row in graph["workflow_runs"]):
        raise ValueError("case has an unfinished workflow")
    if not graph["workflow_runs"]:
        for table in WORKFLOW_TABLES:
            del graph[table]
    return graph


def restore_index(connection, case_id, graph):
    """The enclosing archive transaction owns the full graph and its case."""
    for table, columns in archive_tables("workflow_runs" in graph).items():
        fields = ", ".join(("case_id", *columns))
        placeholders = ", ".join("?" for _ in range(len(columns) + 1))
        connection.executemany(f"INSERT INTO {table} ({fields}) VALUES ({placeholders})", (
            (case_id, *(decode_field(column, value) for column, value in zip(columns, row)))
            for row in graph[table]
        ))


def decode_field(column, value):
    if value is None and column in OPTIONAL_FIELDS:
        return None
    if column == "value":
        if type(value) in (float, int) and 0 <= value <= 8:
            return value
    elif column in INTEGER_FIELDS:
        if type(value) is int and 0 <= value < 2**63:
            return value
    elif isinstance(value, str) and len(value) <= 8192 and "\0" not in value:
        # SQLite TEXT cannot represent unpaired Unicode surrogates.
        value.encode("utf-8")
        if column in ID_FIELDS:
            if re.fullmatch(r"[0-9a-f]{32}", value):
                return value
        elif column == "inventory_sha256":
            if re.fullmatch(r"[0-9a-f]{64}", value):
                return value
        elif column in ("created_at", "started_at", "ended_at"):
            if len(value) <= 100 and datetime.fromisoformat(value).tzinfo is not None:
                return value
        elif column == "parameters":
            decoded = json.loads(value)
            if (isinstance(decoded, dict) and type(decoded.get("sample_bytes")) is int
                    and 0 <= decoded["sample_bytes"] <= 64 * 1024**2
                    and decoded.get("inventory_status") in ("complete", "partial")):
                evidence = decoded.get("evidence_sha256", {})
                if isinstance(evidence, dict) and len(evidence) <= 64 and all(
                    re.fullmatch(r"[0-9a-f]{32}", key) and isinstance(digest, str)
                    and re.fullmatch(r"[0-9a-f]{64}", digest) for key, digest in evidence.items()
                ):
                    return value
        elif column == "relative_path":
            raw = base64.b64decode(value, validate=True)
            if raw and base64.b64encode(raw).decode("ascii") == value:
                return raw
        else:
            return value
    raise ValueError(f"invalid source index field: {column}")


def verify_index(graph, *, with_workflows=False):
    """Use the production constraints to reject duplicates and dangling links."""
    tables = archive_tables(with_workflows)
    if not isinstance(graph, dict) or graph.keys() != tables.keys():
        raise ValueError("invalid source index tables")
    for table, columns in tables.items():
        rows = graph[table]
        if not isinstance(rows, list) or any(
            not isinstance(row, list) or len(row) != len(columns) for row in rows
        ):
            raise ValueError(f"invalid source index rows: {table}")
    connection = sqlite3.connect(":memory:")
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("CREATE TABLE cases (id TEXT PRIMARY KEY)")
        connection.execute("INSERT INTO cases VALUES ('archive')")
        ddl = storage.SOURCE_INDEX_DDL
        if with_workflows:
            ddl = (*ddl, *storage.WORKFLOW_DDL)
        for statement in ddl:
            connection.execute(statement)
        restore_index(connection, "archive", graph)
        if with_workflows and connection.execute(
            "SELECT 1 FROM workflow_runs WHERE status = 'running' OR ended_at IS NULL"
        ).fetchone():
            raise ValueError("archive contains an unfinished workflow")
    except (sqlite3.IntegrityError, binascii.Error, UnicodeError) as error:
        raise ValueError("invalid source index graph") from error
    finally:
        connection.close()
