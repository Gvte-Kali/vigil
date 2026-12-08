#!/usr/bin/env python3
"""Verify the investigation mount set before and after the census."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from vigil.device_manager import verify_resource
from vigil.inspection import open_evidence_path, unique_mount_id
from vigil.system_info import decode_mount as decode  # used by vigil_mount_integrity
from vigil.system_info import mount_records as core_mount_records


SESSION_FIELDS = (
    "mountpoint", "mount_id", "major_minor", "disk_sequence", "path", "disk",
    "capacity", "filesystem", "mount_mode", "block_mode", "disk_mode",
)


def mount_records(lines):
    return (row for row in core_mount_records(lines) if row["zone"] == "/investigation")


def verified_mounts(records, block_path=Path("/sys/dev/block"), *, expected=None):
    mounts = {}
    if expected is not None:
        expected = {row["mountpoint"]: row for row in expected}
    for record in records:
        target = record["mountpoint"]
        if target in mounts:
            raise ValueError(f"{target}: ambiguous mount / montage ambigu")
        verified = verify_resource(record, block_path=block_path)
        if not verified["verified"]:
            raise ValueError(f"{target}: {verified['error']}")
        if expected is not None:
            previous = expected.get(target, {})
            fields = {"major_minor", "disk_sequence", "path"} | (set(previous) & set(SESSION_FIELDS))
            if any(previous.get(key) != verified[key] for key in fields):
                raise ValueError(f"{target}: device context changed / contexte périphérique modifié")
        mounts[target] = {key: verified[key] for key in SESSION_FIELDS}
    if not mounts or expected is not None and set(mounts) != set(expected):
        raise ValueError("Investigation mounts changed or missing / montages d’investigation modifiés ou absents")
    return list(mounts.values())


def read_mounts():
    with Path("/proc/self/mountinfo").open(encoding="utf-8", errors="surrogateescape") as stream:
        return list(mount_records(stream))


def unique_identity(mount):
    target = mount["mountpoint"]
    with open_evidence_path(target, target, mount["mount_id"], directory=True) as descriptor:
        return unique_mount_id(descriptor)


def recheck_mounts(expected):
    mounts = verified_mounts(read_mounts(), expected=expected)
    original = {item["mountpoint"]: item for item in expected}
    for mount in mounts:
        previous = original[mount["mountpoint"]].get("unique_mount_id")
        if previous is not None and unique_identity(mount) != previous:
            raise ValueError(f'{mount["mountpoint"]}: mount instance changed')
    return mounts


def main():
    arguments = sys.argv[1:]
    try:
        if arguments == ["--before-mount"]:
            if read_mounts():
                raise ValueError("/investigation already contains a mount; unmount before starting")
            return 0
        if arguments and (len(arguments) != 2 or arguments[0] != "--capture"):
            raise ValueError("invalid census mount guard arguments")
        context = os.environ.get("VIGIL_DEVICE_CONTEXT")
        mounts = verified_mounts(read_mounts(), expected=json.loads(context) if context else None)
        if arguments:
            for mount in mounts:
                mount["unique_mount_id"] = unique_identity(mount)
            Path(arguments[1]).write_text(json.dumps(mounts), encoding="utf-8")
        for mount in mounts:
            sys.stdout.buffer.write(os.fsencode(mount["mountpoint"]) + b"\0")
    except (OSError, ValueError) as error:
        print(f"Recensement automatique / Automatic census: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
