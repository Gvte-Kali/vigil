"""Explicit approval boundary for API-v2 module implementations.

Discovery is metadata only. The trusted application supplies the approval
policy; neither a manifest nor an imported case can grant execution rights.
This service does not import, launch or sandbox engines.
"""
import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from types import MappingProxyType

from .core import Manifest

ID = re.compile(r"[a-z][a-z0-9_-]*\.[a-z][a-z0-9_-]*")
VERSION = re.compile(r"\d+\.\d+\.\d+")
HEX = re.compile(r"[0-9a-f]{64}")
ENGINE = re.compile(r"[a-z][a-z0-9_]{0,62}")
CAPABILITIES = frozenset({"evidence.read", "results.write"})


def manifest_digest(manifest):
    manifest = Manifest.model_validate(manifest)
    encoded = json.dumps(manifest.model_dump(mode="json"), sort_keys=True,
                         ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()
    if len(encoded) > 65536:
        raise ValueError("manifest exceeds 64 KiB")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class Approval:
    module_id: str
    version: str
    manifest_sha256: str
    engine: str
    capabilities: frozenset[str]

    def __post_init__(self):
        if (not ID.fullmatch(self.module_id) or not VERSION.fullmatch(self.version)
                or not HEX.fullmatch(self.manifest_sha256) or not ENGINE.fullmatch(self.engine)
                or not isinstance(self.capabilities, frozenset)
                or not self.capabilities <= CAPABILITIES or "results.write" not in self.capabilities):
            raise ValueError("invalid module approval")


# No production v2 engine is approved until the isolated implementation and
# its physical acceptance are available. No user-writable approval source.
BUILTIN_APPROVALS = ()


class Catalogue:
    def __init__(self, approvals=BUILTIN_APPROVALS):
        entries = {}
        for approval in approvals:
            if not isinstance(approval, Approval):
                raise ValueError("expected trusted module approval")
            key = (approval.module_id, approval.version)
            if key in entries:
                raise ValueError("duplicate module approval")
            entries[key] = approval
        self._approvals = MappingProxyType(entries)

    def evaluate(self, manifest):
        manifest = Manifest.model_validate(manifest)
        result = {"id": manifest.id, "version": manifest.version, "status": "blocked",
                  "reason": None, "missing_dependencies": []}
        if manifest.api_version != 2:
            return dict(result, reason="legacy_api")
        approval = self._approvals.get((manifest.id, manifest.version))
        if approval is None:
            return dict(result, reason="not_approved")
        if manifest_digest(manifest) != approval.manifest_sha256:
            return dict(result, reason="manifest_changed")
        if (len(set(manifest.capabilities)) != len(manifest.capabilities)
                or frozenset(manifest.capabilities) != approval.capabilities):
            return dict(result, reason="capability_mismatch")
        missing = sorted({name for name in manifest.dependencies
                          if shutil.which(name, path="/usr/bin:/bin") is None})
        if missing:
            return dict(result, reason="missing_dependencies", missing_dependencies=missing)
        return dict(result, status="approved", reason=None)

    def require_approved(self, manifest):
        manifest = Manifest.model_validate(manifest)
        result = self.evaluate(manifest)
        if result["status"] != "approved":
            raise ValueError("module approval denied: " + result["reason"])
        # A logical engine key, never a command, module import or path.
        return self._approvals[(manifest.id, manifest.version)].engine
