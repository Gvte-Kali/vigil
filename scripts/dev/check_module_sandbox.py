#!/usr/bin/env python3
"""Run the M3.3 physical namespace probe using synthetic data only."""
import json
import tempfile
from pathlib import Path

from vigil.module_sandbox import run_probe


def main():
    with tempfile.TemporaryDirectory(prefix="vigil-isolation-") as directory:
        sentinel = Path(directory) / "private-case.sqlite"
        sentinel.write_bytes(b"synthetic private data")
        result = run_probe(b"Vigil M3.3 fixture", sentinel)
        print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
