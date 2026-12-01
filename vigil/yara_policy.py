"""Version-pinned, analyst-reviewed contextual qualification decisions."""
import json
import re
from pathlib import Path

if __package__:
    from .yara_manager import RULE_DIRECTORY
else:
    from yara_manager import RULE_DIRECTORY

POLICY = RULE_DIRECTORY / "qualification.json"
FORMATS = {"pdf", "pe", "elf", "zip", "ole", "unknown"}


def load_policy(path=None):
    path = POLICY if path is None else Path(path)
    try:
        with path.open("rb") as stream:
            raw = stream.read(1024 * 1024 + 1)
    except FileNotFoundError:
        return {}
    if len(raw) > 1024 * 1024:
        raise ValueError("YARA qualification policy too large")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("decisions"), list):
        raise ValueError("Invalid YARA qualification policy")
    result = {}
    for row in data["decisions"]:
        if not isinstance(row, dict):
            raise ValueError("Invalid YARA qualification decision")
        namespace, rule, kind, reason = (row.get(k) for k in ("namespace", "rule", "format", "reason"))
        if not all(isinstance(v, str) for v in (namespace, rule, kind, reason)):
            raise ValueError("Invalid YARA qualification fields")
        if __package__:
            from .yara_catalogue import namespace_origin
        else:
            from yara_catalogue import namespace_origin
        if not namespace_origin(namespace)["source_sha256"]:
            raise ValueError("Qualification requires an exact external source digest")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", rule) or kind not in FORMATS - {"unknown"}:
            raise ValueError("Invalid rule or format")
        if not reason.strip() or len(reason) > 300:
            raise ValueError("Qualification requires a documented reason")
        key = (namespace, rule, kind)
        if key in result:
            raise ValueError("Duplicate qualification decision")
        result[key] = reason
    return result
