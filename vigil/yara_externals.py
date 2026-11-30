"""External variables supplied consistently at compilation and scan time."""
from pathlib import Path

DEFAULT_EXTERNALS = {"filepath": "", "filename": "", "extension": "", "filetype": ""}


def detect_filetype(header):
    """Recognize bounded binary signatures, never infer type from extension."""
    if header.startswith(b"MZ"):
        if len(header) >= 64:
            offset = int.from_bytes(header[60:64], "little")
            if offset >= 64 and header[offset:offset + 4] == b"PE\x00\x00":
                return "EXE"
        return ""
    for magic, kind in (
        (b"\x7fELF", "ELF"), (b"%PDF-", "PDF"),
        (b"GIF87a", "GIF"), (b"GIF89a", "GIF"),
        (b"{\\rtf", "RTF"), (b"MDMP", "MDMP"),
        (b"\xfe\xed\xfa\xce", "MACH-O"), (b"\xce\xfa\xed\xfe", "MACH-O"),
        (b"\xfe\xed\xfa\xcf", "MACH-O"), (b"\xcf\xfa\xed\xfe", "MACH-O"),
    ):
        if header.startswith(magic):
            return kind
    return ""


def file_externals(path, header=b""):
    path = Path(path)
    return {"filepath": str(path), "filename": path.name,
            "extension": path.suffix.lower(), "filetype": detect_filetype(header)}
