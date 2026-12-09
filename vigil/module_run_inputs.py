"""Frozen normalized input registry. Not yet enabled for execution or export."""
import json
from itertools import islice

MAX_INPUTS = 10000
MAX_CONTEXT_BYTES = 16 * 1024**2
PAGE_SIZE = 128


def freeze(connection, case_id, run_id, entries):
    """Populate once inside the caller's run-creation transaction.

    This is groundwork only; the caller must roll back on every exception.
    Until normalized scope and archive support land, do not call from a live run.
    """
    row = connection.execute(
        "SELECT state FROM module_runs WHERE case_id=? AND id=?", (case_id, run_id)
    ).fetchone()
    if row is None or row[0] != "running":
        raise ValueError("input registry requires a running case-owned run")
    if connection.execute(
        "SELECT 1 FROM module_run_inputs WHERE case_id=? AND run_id=? LIMIT 1", (case_id, run_id)
    ).fetchone():
        raise ValueError("input registry already frozen")
    remaining = MAX_CONTEXT_BYTES
    count = 0
    batch = []
    for position, entry in enumerate(islice(entries, MAX_INPUTS+1), 1):
        if position > MAX_INPUTS:
            raise ValueError("input registry exceeds 10,000 entries")
        reference, context = entry
        if not isinstance(reference, str) or not 1 <= len(reference) <= 256 or "\0" in reference:
            raise ValueError("invalid input reference")
        if not isinstance(context, dict):
            raise ValueError("invalid input description")
        encoded = json.dumps(context, ensure_ascii=True, allow_nan=False, separators=(",", ":"), sort_keys=True)
        size = len(encoded.encode())
        remaining -= size + len(reference.encode())
        if size > 65536 or remaining < 0:
            raise ValueError("input registry metadata budget exceeded")
        batch.append((case_id, run_id, position, reference, encoded))
        count = position
        if len(batch) == PAGE_SIZE:
            connection.executemany("INSERT INTO module_run_inputs VALUES (?,?,?,?,?)", batch)
            batch.clear()
    if not count:
        raise ValueError("empty normalized input registry")
    if batch:
        connection.executemany("INSERT INTO module_run_inputs VALUES (?,?,?,?,?)", batch)
    return count


def page(connection, case_id, run_id, *, after=0, limit=PAGE_SIZE):
    if type(after) is not int or not 0 <= after <= MAX_INPUTS or type(limit) is not int or not 1 <= limit <= PAGE_SIZE:
        raise ValueError("invalid input page")
    return [{"position": row[0], "reference": row[1], "context": json.loads(row[2])}
            for row in connection.execute(
                """SELECT position,reference,context FROM module_run_inputs
                   WHERE case_id=? AND run_id=? AND position>? ORDER BY position LIMIT ?""",
                (case_id, run_id, after, limit))]


def descriptor(connection, case_id, run_id):
    """Fingerprint the exact ordered registry, independently of case/run IDs."""
    import hashlib
    digest = hashlib.sha256()
    count = 0
    after = 0
    remaining = MAX_CONTEXT_BYTES
    while True:
        rows = page(connection, case_id, run_id, after=after)
        if not rows:
            break
        for row in rows:
            count += 1
            if row["position"] != count:
                raise ValueError("non-contiguous input registry")
            encoded = json.dumps(row["context"], ensure_ascii=True, allow_nan=False,
                                 separators=(",", ":"), sort_keys=True).encode()
            reference = row["reference"].encode()
            if not isinstance(row["context"], dict) or len(encoded) > 65536:
                raise ValueError("invalid input description")
            remaining -= len(encoded) + len(reference)
            if remaining < 0:
                raise ValueError("input registry metadata budget exceeded")
            # Length prefixes prevent concatenation ambiguity.
            for part in (reference, encoded):
                digest.update(len(part).to_bytes(8, "big"))
                digest.update(part)
        after = rows[-1]["position"]
    if not count:
        raise ValueError("empty normalized input registry")
    return {"count": count, "sha256": digest.hexdigest()}


def contains(connection, case_id, run_id, reference):
    """Case-scoped indexed membership; not an authorization to open a file."""
    return connection.execute(
        """SELECT 1 FROM module_run_inputs WHERE case_id=? AND run_id=? AND reference=?""",
        (case_id, run_id, reference)
    ).fetchone() is not None
