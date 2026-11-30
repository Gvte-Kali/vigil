"""External variables supplied consistently at compilation and scan time."""
from pathlib import Path

DEFAULT_EXTERNALS = {"filepath": "", "filename": "", "extension": ""}


def file_externals(path):
    path = Path(path)
    return {"filepath": str(path), "filename": path.name,
            "extension": path.suffix.lower().lstrip(".")}
