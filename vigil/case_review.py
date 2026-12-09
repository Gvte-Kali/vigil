"""Offline case review over persisted audit events and evidence metadata."""

from datetime import datetime
import re

from . import storage
from .history import case_events


def timeline(state, case_id):
    """Order audit events by recorded time while retaining archival provenance."""
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        events = case_events(connection, case_id, limit=None)
    def key(event):
        try:
            recorded = datetime.fromisoformat(event["timestamp"])
            if recorded.tzinfo is not None:
                return False, recorded, event["sequence"]
        except (ValueError, OverflowError):
            pass
        return True, None, event["sequence"]

    return sorted(events, key=key)


def find_evidence_hashes(state, case_id, digests):
    """Match exact SHA-256 values against registered evidence in a single case."""
    values = tuple(dict.fromkeys(value.lower() for value in digests))
    if not 1 <= len(values) <= 128 or any(re.fullmatch(r"[a-f0-9]{64}", value) is None for value in values):
        raise ValueError("specify between 1 and 128 SHA-256 values")
    placeholders = ", ".join("?" for _ in values)
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        matches = [dict(row) for row in connection.execute(
            f"""SELECT id, path, size, sha256 FROM evidence
                WHERE case_id = ? AND sha256 IN ({placeholders}) ORDER BY sha256, id""", (case_id, *values),
        )]
    return {"scope": "registered_evidence_metadata", "requested": list(values), "matches": matches}
