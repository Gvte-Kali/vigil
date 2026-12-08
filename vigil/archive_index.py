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

ID_FIELDS = {"id", "source_id", "snapshot_id", "partition_id"}
INTEGER_FIELDS = {"partition_number", "byte_offset", "byte_length", "format_version", "size"}
OPTIONAL_FIELDS = {"partition_number", "byte_offset", "byte_length", "partition_uuid",
                   "filesystem_type", "inventory_sha256", "size", "mime_type"}


def export_index(connection, case_id, *, limit):
    graph = {}
    size = 0
    for table, columns in TABLES.items():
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
    return graph


def restore_index(connection, case_id, graph):
    """The enclosing archive transaction owns the full graph and its case."""
    for table, columns in TABLES.items():
        fields = ", ".join(("case_id", *columns))
        placeholders = ", ".join("?" for _ in range(len(columns) + 1))
        connection.executemany(f"INSERT INTO {table} ({fields}) VALUES ({placeholders})", (
            (case_id, *(decode_field(column, value) for column, value in zip(columns, row)))
            for row in graph[table]
        ))


def decode_field(column, value):
    if value is None and column in OPTIONAL_FIELDS:
        return None
    if column in INTEGER_FIELDS:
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
        elif column == "created_at":
            if len(value) <= 100 and datetime.fromisoformat(value).tzinfo is not None:
                return value
        elif column == "relative_path":
            raw = base64.b64decode(value, validate=True)
            if raw and base64.b64encode(raw).decode("ascii") == value:
                return raw
        else:
            return value
    raise ValueError(f"invalid source index field: {column}")


def verify_index(graph):
    """Use the production constraints to reject duplicates and dangling links."""
    if not isinstance(graph, dict) or graph.keys() != TABLES.keys():
        raise ValueError("invalid source index tables")
    for table, columns in TABLES.items():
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
        for statement in storage.SOURCE_INDEX_DDL:
            connection.execute(statement)
        restore_index(connection, "archive", graph)
    except (sqlite3.IntegrityError, binascii.Error, UnicodeError) as error:
        raise ValueError("invalid source index graph") from error
    finally:
        connection.close()
