"""Bounded keyset paging of saved inventory selections.

This is selection infrastructure only. It does not grant live read access,
change the module contract, or represent several runs as a single run.
"""
from . import module_inputs

PAGE_SIZE = 128
MAX_FILES = 10000


def pages(connection, case_id, source_id, snapshot_id, *, partition=None, prefix=None):
    """Yield deterministic pages within a caller-owned SQLite read transaction."""
    for identifier in (case_id, source_id, snapshot_id):
        module_inputs.check_id(identifier)
    if partition is not None:
        module_inputs.check_id(partition)
    if prefix is not None:
        module_inputs.check_path(prefix)
    key = (case_id, source_id, snapshot_id)
    row = connection.execute(
        "SELECT status FROM index_snapshots WHERE case_id=? AND source_id=? AND id=?", key
    ).fetchone()
    if row is None or row["status"] not in ("complete", "partial"):
        raise ValueError("no usable index snapshot in this case")
    conditions = ["case_id=?", "source_id=?", "snapshot_id=?"]
    values = list(key)
    if partition is not None:
        if connection.execute(
            """SELECT 1 FROM index_snapshot_partitions
               WHERE case_id=? AND source_id=? AND snapshot_id=? AND partition_id=?""",
            (*key, partition)
        ).fetchone() is None:
            raise ValueError("partition is outside this snapshot")
        conditions.append("partition_id=?")
        values.append(partition)
    if prefix is not None:
        conditions.extend(("relative_path>=?", "relative_path<?"))
        values.extend((prefix+b"/", prefix+b"0"))
    where = " AND ".join(conditions)
    # Count only up to the accepted maximum plus one, before yielding anything.
    total = connection.execute(
        f"SELECT COUNT(*) FROM (SELECT 1 FROM indexed_files WHERE {where} LIMIT ?)",
        (*values, MAX_FILES+1)
    ).fetchone()[0]
    if total > MAX_FILES:
        raise ValueError("select a narrower scope (maximum 10,000 indexed files)")
    cursor = None
    seen = 0
    while seen < total:
        tail = "" if cursor is None else " AND (partition_id, relative_path) > (?, ?)"
        args = values if cursor is None else [*values, *cursor]
        batch = connection.execute(
            f"""SELECT partition_id, relative_path, size FROM indexed_files
                WHERE {where}{tail} ORDER BY partition_id, relative_path LIMIT ?""",
            (*args, PAGE_SIZE)
        ).fetchall()
        if not batch or seen + len(batch) > total:
            raise ValueError("inventory selection changed during paging")
        seen += len(batch)
        cursor = (batch[-1]["partition_id"], batch[-1]["relative_path"])
        yield batch
