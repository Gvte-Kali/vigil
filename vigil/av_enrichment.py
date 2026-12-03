#!/usr/bin/env python3
"""Read-only, bounded enrichment of an existing Vigil antivirus scan.

This component never executes files from the examined medium, changes their
contents, uploads hashes, or requires administrator privileges. All optional
parsers are isolated in short-lived child processes.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import threading
from typing import Any
import zipfile
import warnings

if __package__:
    from .yara_externals import file_externals
else:
    # Python -I removes the script directory from sys.path.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from yara_externals import file_externals

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "config/yara/vigil_triage.yar"
PROFILE_CONFIG = {
    "standard": {"max_files": 50000, "yara_max": 2000, "yara_size": 16 << 20,
                 "duration": 1800,
                 "parser_max": 300, "parser_size": 16 << 20, "timeout": 12},
    "deep": {"max_files": 150000, "yara_max": 12000, "yara_size": 64 << 20,
             "duration": 5400,
             "parser_max": 2000, "parser_size": 32 << 20, "timeout": 18},
}
SCRIPT_SUFFIXES = {".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf",
                   ".bat", ".cmd", ".hta", ".sh", ".py", ".scr"}
OFFICE_SUFFIXES = {".doc", ".docm", ".dotm", ".xls", ".xlsm", ".xlam", ".ppt", ".pptm", ".ppsm", ".docx", ".xlsx", ".pptx"}
PDF_SUFFIXES = {".pdf"}
LNK_SUFFIXES = {".lnk"}
ARCHIVE_SUFFIXES = {".zip", ".docx", ".docm", ".xlsx", ".xlsm", ".pptx", ".pptm"}
EXECUTABLE_SUFFIXES = {".exe", ".dll", ".sys", ".com", ".scr", ".elf", ".so"}
SUSPICIOUS_SCRIPT = (
    (re.compile(rb"(?i)(?:frombase64string|encodedcommand|invoke-expression|iex\s*\()"), "obfuscation"),
    (re.compile(rb"(?i)(?:downloadstring|invoke-webrequest|new-object\s+net\.webclient)"), "download"),
    (re.compile(rb"(?i)(?:wscript\.shell|createobject\s*\(|reg\s+add\s+)"), "execution"),
)
PDF_MARKERS = (b"/JavaScript", b"/JS", b"/OpenAction", b"/AA", b"/Launch", b"/EmbeddedFile")
RISKY_LNK = re.compile(rb"(?i)(?:powershell(?:\.exe)?|cmd(?:\.exe)?|mshta(?:\.exe)?|wscript(?:\.exe)?)")
READ_LIMIT = 128 << 10
FORMAT_SIGNATURES = ROOT / "config/forensic_signatures.json"
PDFID_PATTERNS = ("JavaScript", "JS", "OpenAction", "AA", "Launch", "EmbeddedFile", "RichMedia")
FINDING_LIMIT = 250
INFORMATIONAL_YARA = {"domain", "ip", "url", "contains_base64", "base64_table", "big_numbers1"}

# Pinned upstream YARA-Rules/rules source digests, independently inspected.
# These flags indicate file properties or generic strings, not malware by themselves.
REVIEWED_INFORMATIONAL = {
    ("community_8cfd7016932be2bd3cb81780ed5b079d5f0c68f36cda2ae515558d92843988ad", "multiple_versions"): "PDF incremental updates are ordinary",
    ("community_8cfd7016932be2bd3cb81780ed5b079d5f0c68f36cda2ae515558d92843988ad", "multiple_filtering"): "PDF filter combinations are not malicious by themselves",
    ("community_8cfd7016932be2bd3cb81780ed5b079d5f0c68f36cda2ae515558d92843988ad", "invalid_trailer_structure"): "PDF structure heuristic is not proof of malware",
    ("community_0cee6b7f3606bb49b74dc88a70ec75a0384c6e8c0845c2d08f9174608e15a577", "Misc_Suspicious_Strings"): "Generic words and operating-system paths",
    ("community_0cee6b7f3606bb49b74dc88a70ec75a0384c6e8c0845c2d08f9174608e15a577", "Browsers"): "Browser references are common in benign files",
    ("community_0cee6b7f3606bb49b74dc88a70ec75a0384c6e8c0845c2d08f9174608e15a577", "Qemu_Detection"): "Virtualization product name is informational",
    ("community_886ffb7bff349189b4cfe6d7d702040f504d036fb02e66e2233e6554a9346145", "CRC32_poly_Constant"): "Standard CRC32 algorithm constant",
    ("community_886ffb7bff349189b4cfe6d7d702040f504d036fb02e66e2233e6554a9346145", "CRC32_table"): "Standard CRC32 algorithm table",
    ("community_716e0de505193587ea61deb82fa6d2a0526a960987886778e3ea7d2fb1d5dec7", "maldoc_OLE_file_magic_number"): "OLE file signature alone is not malicious",
    ("community_31d701c86633667bf0310c64ad768aba8d04811a6d4b8a61b9f946a63f97c400", "office_document_vba"): "Macro presence needs active-behaviour correlation",
    ("community_31ad71415c762b652abc3a16b12d56a6926f38cbc008411966900189ab464973", "powershell"): "Generic occurrence of the word PowerShell",
    ("community_7185b83fcfe0225cc6765eedbd9ad344dea36cd29c1af2e3546b5211f4598ede", "rat_rdp"): "Any RDP registry string, not an observed remote-access action",
    ("community_7185b83fcfe0225cc6765eedbd9ad344dea36cd29c1af2e3546b5211f4598ede", "cred_ff"): "Any Firefox profile database name, not credential theft",
    ("community_7185b83fcfe0225cc6765eedbd9ad344dea36cd29c1af2e3546b5211f4598ede", "spreading_file"): "Any autorun.inf or desktop.ini name, not malware propagation",
    ("community_7185b83fcfe0225cc6765eedbd9ad344dea36cd29c1af2e3546b5211f4598ede", "ldpreload"): "Common libc function names, not an observed LD_PRELOAD attack",
}
REVIEWED_PDF_CONDITIONAL = {
    ("community_7f95375550048b9ea308a5ccc1afc70ecccdf79f8f6f362382f0eb2f88fdadee",
     "possible_includes_base64_packed_functions"): "Generic base64 in a PDF without active PDFiD features",
}




def yara_origin(namespace):
    if __package__:
        from .yara_catalogue import namespace_origin
    else:
        from yara_catalogue import namespace_origin
    return namespace_origin(namespace)


def yara_qualification(match, kind="unknown", policy=None, pdf_features=None):
    """Return severity and an auditable reason; unknown origins fail closed."""
    namespace = str(match.namespace)
    name = str(match.rule).casefold()
    origin = yara_origin(namespace)
    if namespace in {"vigil", "custom"}:
        return "suspicious", "analyst_or_native_rule"
    if origin["collection"] == "unknown":
        return "suspicious", "unknown_origin"
    # Reviewed upstream deprecated/Android/Android_Metasploit.yar.
    # Only generic textual hits in a PDF with no PDFiD active-feature hits.
    if (namespace == "community_254d1b0de30b47e2e0f246bfc9c8ea0fa1fbb4e2b07523643df6f3434964926f"
            and str(match.rule) == "android_meterpreter" and kind == "pdf"
            and pdf_features == []):
        identifiers = {getattr(item, "identifier", None) if not isinstance(item, tuple)
                       else item[1] for item in getattr(match, "strings", ())}
        if identifiers and identifiers <= {"$stopEval", "$stopBase64"}:
            return "informational", "reviewed_android_generic_text_in_pdf"
    reviewed = REVIEWED_INFORMATIONAL.get((namespace, str(match.rule)))
    if reviewed:
        return "informational", "reviewed_upstream: " + reviewed
    conditional = REVIEWED_PDF_CONDITIONAL.get((namespace, str(match.rule)))
    if conditional and kind == "pdf" and pdf_features == []:
        return "informational", "reviewed_upstream: " + conditional
    decision = (policy or {}).get((namespace, str(match.rule), kind))
    if decision:
        return "informational", "reviewed_source: " + decision
    if origin["collection"] == "community" and name in INFORMATIONAL_YARA:
        return "informational", "community_generic_indicator"
    if origin["collection"] == "community" and kind == "pdf" and name in {"vmware_detection", "qemu_detection", "vmdetect"}:
        return "informational", "community_virtualization_indicator_in_pdf"
    return "suspicious", "no_contextual_downgrade"


def qualify_yara(match, kind="unknown"):
    return yara_qualification(match, kind)[0]


ENGINE_LIMIT = 15
MAX_RESULT_BYTES = 192 << 10


def localize(fr: str, en: str, language: str) -> str:
    return en if language == "en" else fr


def finding(tool: str, path: str, code: str, severity: str, detail: str) -> dict[str, str]:
    return {"tool": tool, "path": path, "code": code, "severity": severity, "detail": detail[:300]}


def identify(path: Path, header: bytes) -> str:
    if header.startswith(b"MZ"):
        return "pe"
    if header.startswith(b"\x7fELF"):
        return "elf"
    if header.startswith(b"%PDF-"):
        return "pdf"
    if header.startswith(b"PK\x03\x04"):
        return "zip"
    if header.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "ole"
    return "unknown"


def load_format_signatures():
    """Reuse the local signature database from Vigil format audit."""
    try:
        data = json.loads(FORMAT_SIGNATURES.read_text(encoding="utf-8"))
        rows = []
        for entry in data.get("signatures", []):
            value = bytes.fromhex(entry.get("hex", ""))
            if 1 <= len(value) <= 64:
                rows.append((entry.get("nom", "format"), value, int(entry.get("offset_max", 0))))
        return rows
    except (OSError, ValueError, TypeError):
        return []


def pdfid_scan(path: Path, executable: str, timeout: int):
    """Use the installed PDFiD utility without executing PDF contents."""
    result = subprocess.run([executable, str(path)], capture_output=True, text=True,
                            timeout=timeout, check=False)
    if result.returncode:
        raise ValueError(f"PDFiD exit {result.returncode}")
    found = []
    seen = set()
    for line in result.stdout.splitlines():
        match = re.match(r"^\s*/(JavaScript|JS|OpenAction|AA|Launch|EmbeddedFile|RichMedia)\s+(\d+)(?:\s*\(\d+\))?\s*$", line)
        if match:
            seen.add(match.group(1))
            if int(match.group(2)):
                found.append((match.group(1), int(match.group(2))))
    if not {"JavaScript", "JS", "OpenAction", "AA", "Launch", "EmbeddedFile"}.issubset(seen):
        raise ValueError("Incomplete PDFiD output")
    return found


def qualify_pdf_features(parsed, header):
    """PDFiD takes precedence over raw byte matches; features are not proof of malware."""
    if parsed is not None:
        tokens = {token.lower(): count for token, count in parsed if count > 0}
        for token, count in tokens.items():
            severity = "suspicious" if token in {"javascript", "js", "launch", "aa"} else "informational"
            yield "pdfid", token, severity, f"PDFiD reported {count} instance(s) of /{token}"
    else:
        for marker in PDF_MARKERS:
            if re.search(re.escape(marker) + rb"(?=[\x00\t\n\x0c\r /<>\[\](){}%]|$)", header):
                token = marker.decode("ascii").lstrip("/").lower()
                severity = "suspicious" if token in {"javascript", "js", "launch", "aa"} else "informational"
                yield "pdf", token, severity, "Unconfirmed raw PDF marker; parser unavailable or failed"


def read_head(path: Path, limit: int = READ_LIMIT) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    descriptor = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise OSError("not a regular file")
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            return stream.read(limit)
    finally:
        os.close(descriptor)


def inventory(roots: list[Path], limit: int):
    """Single filesystem traversal, no symlinks or nested filesystems."""
    count = 0
    directory_errors = []
    def walk_error(error):
        directory_errors.append(Path(error.filename or "<unknown>"))
    for root in roots:
        expected = root.lstat()
        if not stat.S_ISDIR(expected.st_mode) or root.is_symlink():
            raise ValueError(f"unsafe scan directory: {root}")
        for current, dirs, names in os.walk(root, topdown=True, followlinks=False,
                                            onerror=walk_error):
            safe_dirs = []
            for name in sorted(dirs):
                child = Path(current) / name
                try:
                    info = child.lstat()
                    if stat.S_ISDIR(info.st_mode) and info.st_dev == expected.st_dev:
                        safe_dirs.append(name)
                    elif not stat.S_ISLNK(info.st_mode):
                        directory_errors.append(child)
                except OSError:
                    directory_errors.append(child)
            dirs[:] = safe_dirs
            for name in sorted(names):
                path = Path(current) / name
                try:
                    metadata = path.lstat()
                except OSError:
                    yield path, None
                    continue
                if not stat.S_ISREG(metadata.st_mode) or metadata.st_dev != expected.st_dev:
                    continue
                count += 1
                if count > limit:
                    yield path, "limit"
                    return
                yield path, metadata
    for failed in directory_errors:
        yield failed, None


def digest(path: Path, limit: int = 128 << 20) -> str | None:
    if path.stat(follow_symlinks=False).st_size > limit:
        return None
    h = hashlib.sha256()
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        with os.fdopen(fd, "rb", closefd=False) as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                h.update(chunk)
    finally:
        os.close(fd)
    return h.hexdigest()


def entropy(data: bytes) -> float:
    if not data:
        return 0.0
    counts = Counter(data)
    return -sum((n / len(data)) * math.log2(n / len(data)) for n in counts.values())


def inspect_zip(path: Path) -> tuple[bool, bool]:
    """Only inspect the central directory; never extract archive members."""
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if len(members) > 5000:
            return False, True
        return any(member.flag_bits & 1 for member in members), False


def parser_worker(kind: str, target: str) -> dict[str, Any]:
    """Executed only in the bounded subprocess, never in the main scanner."""
    if kind == "office":
        from oletools.olevba import VBA_Parser
        parser = VBA_Parser(target)
        try:
            macros = bool(parser.detect_vba_macros())
            clues = [str(row[1]) for row in parser.analyze_macros()] if macros else []
            return {"macro": macros, "clues": clues[:12]}
        finally:
            parser.close()
    if kind == "lnk":
        from LnkParse3 import lnk_file
        with open(target, "rb") as stream:
            obj = lnk_file(stream)
            payload = obj.get_json()
        return {"metadata": str(payload)[:2500]}
    raise ValueError("unsupported parser")


def isolated_parser(kind: str, target: Path, timeout: int) -> dict[str, Any]:
    worker = [sys.executable, "-I", str(Path(__file__).resolve()), "--worker", kind, str(target)]
    def limits():
        try:
            import resource
            resource.setrlimit(resource.RLIMIT_CPU, (timeout, timeout + 1))
            memory = 768 << 20
            resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
            resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
            resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
        except (OSError, ValueError):
            pass
    result = subprocess.run(worker, capture_output=True, timeout=timeout + 2,
                            check=False, preexec_fn=limits)
    if result.returncode:
        diagnostic = result.stderr.decode("utf-8", "replace").strip().splitlines()
        # The exception is normally on the last line, not at the start of the traceback.
        raise RuntimeError(f"exit {result.returncode}: " + (diagnostic[-1][-500:] if diagnostic else "no diagnostic"))
    if len(result.stdout) > MAX_RESULT_BYTES:
        raise RuntimeError("parser output exceeds limit")
    value = json.loads(result.stdout)
    if not isinstance(value, dict):
        raise ValueError("invalid parser output")
    return value


def compile_yara_snapshot(profile='deep'):
    try:
        if __package__:
            from .yara_manager import snapshot
        else:
            from yara_manager import snapshot
        compiled, digest = snapshot(profile)
        return compiled, None, digest
    except ImportError as error:
        return None, f"yara-python unavailable: {error}", None
    except Exception as error:
        return None, f"YARA compilation failed: {error}", None


def compile_yara():
    compiled, issue, _ = compile_yara_snapshot()
    return compiled, issue


def run_scan(roots: list[Path], profile: str, *, rules: Path | None = None,
             language: str = "fr", progress=None, finding_progress=None) -> dict[str, Any]:
    if profile not in PROFILE_CONFIG:
        raise ValueError("invalid profile")
    settings = PROFILE_CONFIG[profile]
    begun = time.monotonic()
    started_utc = datetime.now(timezone.utc).isoformat()
    evidence = []
    raw_yara = []
    yara_diagnostics = []
    parser_diagnostics = []
    information = Counter()
    yara_audit = Counter()
    skipped = Counter()
    counts = Counter()
    if __package__:
        from .yara_policy import load_policy
    else:
        from yara_policy import load_policy
    policy_error = None
    try:
        qualification_policy = load_policy()
    except (OSError, ValueError) as error:
        qualification_policy = {}
        policy_error = str(error)
    engines = {"scripts": "ok", "autorun": "ok", "pdf": "ok",
               "archive": "ok", "format": "ok", "yara": "unavailable",
               "office": "unavailable", "lnk": "unavailable"}
    if profile == "deep":
        engines.update({"entropy": "ok", "reputation": "not_configured", "signatures": "unavailable"})
    pdfid_binary = shutil.which("pdfid") or shutil.which("pdfid.py")
    if not pdfid_binary:
        venv_pdfid = Path(sys.executable).parent / "pdfid"
        if venv_pdfid.is_file():
            pdfid_binary = str(venv_pdfid)
    engines["pdfid"] = "ok" if pdfid_binary else "unavailable"
    format_signatures = load_format_signatures()
    engines["forensic_signatures"] = "ok" if format_signatures else "unavailable"
    yara_seconds = 0.0
    if progress:
        progress("Preparing YARA rules", 0)
    yara_rules, yara_issue, yara_digest = compile_yara_snapshot(profile)
    if yara_rules is not None:
        engines["yara"] = "ok"
    else:
        skipped["yara_unavailable"] += 1
    office_ok = importlib.util.find_spec("oletools") is not None
    lnk_ok = importlib.util.find_spec("LnkParse3") is not None
    engines["office"] = "ok" if office_ok else "unavailable"
    engines["lnk"] = "ok" if lnk_ok else "unavailable"
    if not office_ok:
        skipped["office_parser_unavailable"] += 1
    if not lnk_ok:
        skipped["lnk_parser_unavailable"] += 1
    # A missing optional local hash corpus is informational, not a network request.
    hash_file = Path(os.environ.get("VIGIL_AV_HASH_LIST",
                                     str(ROOT / "config/antivirus/sha256-denylist.txt")))
    denylist = set()
    if (profile == "deep" and hash_file.is_file() and not hash_file.is_symlink()
            and hash_file.stat().st_size <= 1 << 20 and not hash_file.is_relative_to("/investigation")):
        for line in hash_file.read_text(encoding="utf-8", errors="replace").splitlines():
            value = line.split("#", 1)[0].strip().lower()
            if re.fullmatch(r"[a-f0-9]{64}", value):
                denylist.add(value)
        engines["reputation"] = "ok" if denylist else "not_configured"
    if profile == "deep" and shutil.which("osslsigncode"):
        engines["signatures"] = "ok"
    tasks = Counter()
    def parser_failure(engine, path, error):
        skipped[engine + "_errors"] += 1
        message = str(error)[:500]
        if len(parser_diagnostics) < 1000:
            parser_diagnostics.append({"engine": engine, "path": str(path), "message": message})
        print(f"{engine} error: {str(path)!r}: {message!r}", file=sys.stderr)
        emit(engine, path, "parser_error", "uninspected", message)
    def emit(tool, path, code, severity, detail):
        counts[severity] += 1
        if finding_progress:
            finding_progress(tool, str(path), code, severity, dict(counts))
        if severity == "informational":
            information[f"{tool}:{code}"] += 1
            return
        if len(evidence) < FINDING_LIMIT:
            evidence.append(finding(tool, str(path), code, severity, detail))
        else:
            # Keep threats ahead of lower-priority evidence when the report fills.
            if severity == "threat":
                for index in range(len(evidence) - 1, -1, -1):
                    if evidence[index]["severity"] != "threat":
                        evidence[index] = finding(tool, str(path), code, severity, detail)
                        break
            skipped["findings_truncated"] += 1

    for path, metadata in inventory(roots, settings["max_files"]):
        if time.monotonic() - begun > settings["duration"]:
            skipped["time_budget"] += 1
            break
        if metadata == "limit":
            skipped["file_limit"] += 1
            break
        if metadata is None:
            skipped["unreadable_metadata"] += 1
            continue
        counts["files"] += 1
        if progress:
            progress("Inspecting files", counts["files"])
        suffix = path.suffix.casefold()
        if path.name.startswith("."):
            counts["hidden"] += 1
        try:
            header = read_head(path)
        except (OSError, PermissionError):
            skipped["unreadable_files"] += 1
            continue
        kind = identify(path, header)
        parsed_pdf = None
        if format_signatures:
            matched = [name for name, signature, offset in format_signatures
                       if (header.find(signature) >= 0 and header.find(signature) <= max(0, offset))]
            if matched:
                counts["forensic_signatures_matched"] += 1
                if suffix in {".jpg", ".jpeg", ".png"} and any(
                        token in matched[0].lower() for token in ("executable", "archive", "document pdf")):
                    emit("format", path, "magic_mismatch", "suspicious",
                         "Forensic magic signature: " + matched[0])
        if suffix in EXECUTABLE_SUFFIXES or kind in {"pe", "elf"}:
            counts["executables"] += 1
        if suffix in EXECUTABLE_SUFFIXES and kind not in {"pe", "elf"}:
            emit("format", path, "mismatch", "suspicious", "Executable extension does not match file signature")
        if suffix in PDF_SUFFIXES and kind != "pdf":
            emit("format", path, "mismatch", "suspicious", "PDF extension does not match file signature")
        if kind == "pe" and suffix not in EXECUTABLE_SUFFIXES:
            emit("format", path, "hidden_pe", "suspicious", "PE executable with misleading extension")
        if kind == "zip" and suffix not in ARCHIVE_SUFFIXES | {".jar", ".apk", ".odt", ".ods", ".epub", ".whl"}:
            emit("format", path, "hidden_zip", "suspicious", "ZIP container with unexpected extension")
        if path.name.casefold() == "autorun.inf" or suffix in {".desktop", ".service"}:
            emit("autorun", path, "autorun_present", "suspicious", "Potential automatic execution configuration")
        if suffix in SCRIPT_SUFFIXES:
            counts["scripts"] += 1
            for pattern, label in SUSPICIOUS_SCRIPT:
                if pattern.search(header):
                    emit("scripts", path, label, "suspicious", f"Static script indicator: {label}")
        if kind == "pdf":
            counts["pdf"] += 1
            parsed_pdf = None
            if pdfid_binary and metadata.st_size <= settings["parser_size"] and tasks["pdfid"] < settings["parser_max"]:
                tasks["pdfid"] += 1
                try:
                    if progress:
                        progress("PDF checks", counts["files"])
                    parsed_pdf = pdfid_scan(path, pdfid_binary, settings["timeout"])
                except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                    parser_failure("pdfid", path, error)
            elif not pdfid_binary:
                skipped["pdfid_unavailable"] += 1
            else:
                skipped["pdfid_budget"] += 1
            for tool, token, severity, detail in qualify_pdf_features(parsed_pdf, header):
                emit(tool, path, token, severity, detail)
        if (kind == "zip" or suffix in ARCHIVE_SUFFIXES) and metadata.st_size <= settings["parser_size"]:
            try:
                encrypted, too_many = inspect_zip(path)
                if encrypted:
                    emit("archive", path, "encrypted", "uninspected", "Encrypted ZIP member; contents not inspected")
                if too_many:
                    skipped["archive_member_limit"] += 1
            except (zipfile.BadZipFile, OSError):
                skipped["archive_unreadable"] += 1
        elif kind == "zip" or suffix in ARCHIVE_SUFFIXES:
            skipped["archive_too_large"] += 1
        if kind == "ole" or (suffix in OFFICE_SUFFIXES and kind == "zip"):
            counts["office"] += 1
            if not office_ok:
                skipped["office_not_scanned"] += 1
            elif metadata.st_size > settings["parser_size"] or tasks["office"] >= settings["parser_max"]:
                skipped["office_budget"] += 1
            else:
                tasks["office"] += 1
                try:
                    if progress:
                        progress("Office checks", counts["files"])
                    office = isolated_parser("office", path, settings["timeout"])
                    if office.get("macro"):
                        emit("oletools", path, "vba_macro", "suspicious",
                             "VBA macro present: " + ", ".join(office.get("clues", []))[:150])
                except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
                    parser_failure("office", path, error)
        if suffix in LNK_SUFFIXES:
            counts["lnk"] += 1
            if RISKY_LNK.search(header) or RISKY_LNK.search(header.decode("utf-16le", "ignore").encode("utf-8")):
                emit("lnk", path, "launcher", "suspicious", "Potential command interpreter or script launcher")
            if not lnk_ok:
                skipped["lnk_not_scanned"] += 1
            elif metadata.st_size > settings["parser_size"] or tasks["lnk"] >= settings["parser_max"]:
                skipped["lnk_budget"] += 1
            else:
                tasks["lnk"] += 1
                try:
                    if progress:
                        progress("Shortcut checks", counts["files"])
                    parsed = isolated_parser("lnk", path, settings["timeout"])
                    if re.search(r"(?i)(powershell|mshta|wscript|cmd\.exe)", parsed.get("metadata", "")):
                        emit("lnkparse3", path, "launcher", "suspicious", "Script interpreter referenced by shortcut")
                except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
                    parser_failure("lnk", path, error)
        yara_target = (profile == "deep" or kind in {"pe", "elf", "pdf", "ole"}
                       or suffix in (SCRIPT_SUFFIXES | OFFICE_SUFFIXES | PDF_SUFFIXES
                                     | LNK_SUFFIXES | EXECUTABLE_SUFFIXES))
        counts["yara_eligible" if yara_target else "yara_profile_excluded"] += 1
        if yara_rules and yara_target:
            if metadata.st_size > settings["yara_size"] or tasks["yara"] >= settings["yara_max"]:
                skipped["yara_budget"] += 1
                skipped["yara_size_limit" if metadata.st_size > settings["yara_size"] else "yara_count_limit"] += 1
                reason = ("file_size_limit" if metadata.st_size > settings["yara_size"] else "file_count_limit")
                detail = (f"YARA file size {metadata.st_size} exceeds {settings['yara_size']} bytes"
                          if reason == "file_size_limit" else f"YARA file count limit {settings['yara_max']} reached")
                if len(yara_diagnostics) < 1000:
                    yara_diagnostics.append({"path": str(path), "message": detail, "type": reason})
                emit("yara", path, reason, "uninspected", detail)
            else:
                tasks["yara"] += 1
                counts["yara_attempted"] += 1
                yara_started = time.monotonic()
                try:
                    with warnings.catch_warnings(record=True) as captured:
                        warnings.simplefilter("always", RuntimeWarning)
                        if progress:
                            progress("YARA matching", counts["files"])
                        matches = yara_rules.match(filepath=str(path), timeout=min(60 if profile == "deep" else settings["timeout"], max(1, int(settings["duration"] - (time.monotonic() - begun)))), externals=file_externals(path, header))
                    counts["yara_files"] += 1
                    counts["yara_bytes"] += metadata.st_size
                    for warning in captured:
                        skipped["yara_warnings"] += 1
                        if len(yara_diagnostics) < 1000:
                            yara_diagnostics.append({"path": str(path), "message": str(warning.message), "type": "warning"})
                        print(f"YARA warning: {str(path)!r}: {str(warning.message)!r}", file=sys.stderr)
                    if captured:
                        emit("yara", path, "match_limit", "uninspected", "YARA reported a scan warning; some matches may be incomplete")
                    for match in matches:
                        counts["yara_matches"] += 1
                        severity, reason = yara_qualification(match, kind, qualification_policy, parsed_pdf)
                        origin = yara_origin(str(match.namespace))
                        audit_key = (str(match.namespace), str(match.rule), kind, severity)
                        if audit_key in yara_audit or len(yara_audit) < 10000:
                            yara_audit[audit_key] += 1
                        else:
                            skipped["yara_audit_overflow"] += 1
                        if len(raw_yara) < 10000:
                            raw_yara.append({"path": str(path), "rule": str(match.rule),
                                             "namespace": str(match.namespace), "severity": severity,
                                             "format": kind, "qualification_reason": reason, **origin})
                        else:
                            skipped["yara_raw_truncated"] += 1
                        emit("yara", path, str(match.rule), severity,
                             f"YARA match: {origin['collection']}:{match.rule} [{match.namespace}]")
                except Exception as error:
                    skipped["yara_errors"] += 1
                    if error.__class__.__name__ == "TimeoutError":
                        skipped["yara_timeouts"] += 1
                    if len(yara_diagnostics) < 1000:
                        yara_diagnostics.append({"path": str(path), "message": str(error), "type": "error"})
                    print(f"YARA error: {str(path)!r}: {str(error)!r}", file=sys.stderr)
                    emit("yara", path, "scan_error", "uninspected", "YARA scan failed: " + str(error))
                finally:
                    yara_seconds += time.monotonic() - yara_started
        if profile == "deep":
            if kind == "unknown" and metadata.st_size:
                sample = header[:1 << 20]
                if entropy(sample) >= 7.5:
                    emit("entropy", path, "high_entropy", "informational", "High sample entropy alone is not evidence of malware")
            if denylist:
                if metadata.st_size > 128 << 20:
                    skipped["hash_budget"] += 1
                else:
                    try:
                        if digest(path) in denylist:
                            emit("reputation", path, "known_hash", "threat", "SHA-256 matches the local trusted denylist")
                    except OSError:
                        skipped["hash_errors"] += 1
            if kind == "pe" and engines["signatures"] == "ok" and tasks["signatures"] >= 100:
                skipped["signature_budget"] += 1
            if kind == "pe" and engines["signatures"] == "ok" and tasks["signatures"] < 100:
                tasks["signatures"] += 1
                try:
                    if progress:
                        progress("Signature checks", counts["files"])
                    result = subprocess.run(["osslsigncode", "verify", "-in", str(path)],
                                            capture_output=True, text=True, timeout=12, check=False)
                    if result.returncode:
                        counts["unsigned_or_invalid"] += 1
                except (OSError, subprocess.TimeoutExpired):
                    skipped["signature_errors"] += 1
    # Missing engines matter only when they were needed for this scan.
    issue_keys = ("unreadable_metadata", "unreadable_files", "file_limit", "findings_truncated",
                  "office_not_scanned", "lnk_not_scanned", "office_budget", "lnk_budget",
                  "office_errors", "lnk_errors", "pdfid_unavailable", "pdfid_budget",
                  "pdfid_errors", "yara_budget", "yara_errors", "yara_warnings", "archive_member_limit",
                  "time_budget", "hash_budget", "signature_budget",
                  "archive_unreadable", "archive_too_large", "hash_errors", "signature_errors")
    coverage_issues = [f"{key}: {skipped[key]}" for key in issue_keys if skipped[key]]
    if counts["uninspected"]:
        coverage_issues.append(f"uninspected indicators: {counts['uninspected']}")
    if policy_error:
        coverage_issues.append("YARA qualification policy rejected: " + policy_error)
    if yara_rules is None:
        coverage_issues.append(yara_issue or "YARA unavailable")
    if profile == "deep" and not denylist:
        coverage_issues.append("offline SHA-256 reference list is empty; reputation coverage unavailable")
    # Correlation is descriptive: independent tools may share the same underlying evidence.
    correlated = {}
    for record in evidence:
        if record["severity"] not in {"threat", "suspicious"}:
            continue
        row = correlated.setdefault(record["path"], set())
        tool = record["tool"]
        row.add({"pdfid": "pdf", "lnkparse3": "lnk"}.get(tool, tool))
    yara_limited = any(skipped[key] for key in ("yara_budget", "yara_errors", "yara_warnings",
                                                "time_budget", "unreadable_metadata", "unreadable_files"))
    try:
        yara_rule_count = sum(1 for _ in yara_rules) if yara_rules is not None else None
    except TypeError:
        yara_rule_count = None
    yara_unavailable = bool(yara_issue and yara_issue.startswith("yara-python unavailable"))
    yara_status = {
        "execution": ("unavailable" if yara_unavailable else "failed") if yara_rules is None else
                     ("failed" if skipped["yara_errors"] and not counts["yara_files"] else
                      "warnings" if skipped["yara_errors"] or skipped["yara_warnings"] else "success"),
        "coverage": "not_evaluated" if yara_rules is None else "limited" if yara_limited else "complete",
        "compilation": "not_run" if yara_unavailable else "failed" if yara_rules is None else "success",
        "profile": profile,
        "rules": yara_rule_count, "sha256": yara_digest, "eligible": counts["yara_eligible"],
        "scanned": counts["yara_files"], "profile_excluded": counts["yara_profile_excluded"],
        "size_limit": skipped["yara_size_limit"], "count_limit": skipped["yara_count_limit"],
        "errors": skipped["yara_errors"], "timeouts": skipped["yara_timeouts"],
        "matches": counts["yara_matches"], "duration_seconds": round(yara_seconds, 2),
    }
    return {
        "correlations": [{"path": path, "engines": sorted(tools)}
                         for path, tools in sorted(correlated.items()) if len(tools) > 1],
        "schema_version": 2, "profile": profile, "yara_status": yara_status,
        "started_utc": started_utc,
        "duration_seconds": round(time.monotonic() - begun, 2),
        "roots": [str(root) for root in roots],
        "counts": dict(counts), "engines": engines, "skipped": dict(skipped),
        "yara_rules_sha256": yara_digest,
        "findings": evidence, "yara_matches": raw_yara, "yara_diagnostics": yara_diagnostics,
        "parser_diagnostics": parser_diagnostics,
        "informational_summary": dict(information),
        "yara_audit": [{"namespace": ns, "rule": rule, "format": kind, "severity": severity,
                        "matches": count, **yara_origin(ns)}
                       for (ns, rule, kind, severity), count in yara_audit.most_common(10000)],
        "yara_audit_truncated": skipped["yara_audit_overflow"],
        "coverage_issues": coverage_issues,
        "coverage": "partial" if coverage_issues else "complete",
        "verdict": ("threat" if counts["threat"] else "suspicious" if counts["suspicious"]
                    else "incomplete" if coverage_issues or counts["uninspected"] else "clean"),
    }


def diagnostic() -> dict[str, str]:
    """Report each optional engine without requiring a mounted device or sudo."""
    yara_rules, yara_issue = compile_yara()
    return {
        "clamav": shutil.which("clamscan") or "unavailable",
        "yara_python": "ready" if yara_rules is not None else (yara_issue or "unavailable"),
        "oletools": "ready" if importlib.util.find_spec("oletools") else "unavailable",
        "LnkParse3": "ready" if importlib.util.find_spec("LnkParse3") else "unavailable",
        "pdfid": shutil.which("pdfid") or shutil.which("pdfid.py") or "unavailable",
        "osslsigncode": shutil.which("osslsigncode") or "unavailable",
        "forensic_signatures": "ready" if load_format_signatures() else "unavailable",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Vigil read-only antivirus enrichment")
    parser.add_argument("--root", type=Path, action="append", required=False)
    parser.add_argument("--profile", choices=sorted(PROFILE_CONFIG), default="standard")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--doctor", action="store_true", help="Report installed scanner engines")
    parser.add_argument("--worker", choices=("office", "lnk"))
    parser.add_argument("target", nargs="?")
    args = parser.parse_args(argv)
    if args.doctor:
        print(json.dumps(diagnostic(), ensure_ascii=False, indent=2))
        return 0
    if args.worker:
        if not args.target:
            parser.error("worker requires a target")
        print(json.dumps(parser_worker(args.worker, args.target), ensure_ascii=False))
        return 0
    if not args.root or not args.output:
        parser.error("--root and --output are required")
    if os.geteuid() == 0:
        parser.error("the enrichment scan must not run as root")
    roots = [path.absolute() for path in args.root]
    if any(path.is_symlink() or not path.is_dir() for path in roots):
        parser.error("scan roots must be existing real directories")
    # Keep JSON output and worker protocol unchanged. Only the top-level scan
    # publishes progress, on a separate stream from the result.
    if __package__:
        from .progress import LiveActivity, duration
        from .terminal_panels import enrichment_dashboard, ui, phrase
    else:
        from progress import LiveActivity, duration
        from terminal_panels import enrichment_dashboard, ui, phrase
    from collections import deque
    recent = deque(maxlen=4)
    latest = [ui("Preparing rules"), 0]
    metrics = {}
    def publish():
        activity.set_state(*latest, tuple(metrics.items()), tuple(recent))
    def update(label, count):
        latest[:] = ui(label), count
        publish()
    def observed(tool, path, code, severity, counts):
        metrics.update({label: counts.get(key, 0) for key, label in (
            ("threat", "Threat indicators"), ("suspicious", "Suspicious indicators"),
            ("uninspected", "Uninspected indicators"), ("informational", "Informational indicators"))})
        if severity != "informational":
            recent.append(f"[{ui(severity)}] {tool}: {code} | {path}")
        publish()
    activity = LiveActivity("enrichment", dashboard=enrichment_dashboard,
                      formatter=lambda state, elapsed, dots: (
                          None, f"{state[0]}{dots} | {phrase('fichiers', 'files')} {state[1]} | {phrase('durée', 'elapsed')} {duration(elapsed)} | " +
                          " | ".join(f"{ui(key)}: {value}" for key, value in state[2])))
    update(*latest)
    with activity:
        result = run_scan(roots, args.profile, language=os.environ.get("VIGIL_LANG", "fr"),
                          progress=update, finding_progress=observed)
        activity.outcome("Completed" if result["coverage"] == "complete" else "Partial",
                         phrase("Contrôles complémentaires", "Additional checks"))
    dest = args.output.absolute()
    if dest.is_symlink() or dest.is_relative_to(Path("/investigation")):
        parser.error("result output cannot be on the evidence volume")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, mode="w", encoding="utf-8",
                                     prefix=".vigil-av-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(result, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, dest)
        finally:
            temporary.unlink(missing_ok=True)
    language = os.environ.get("VIGIL_LANG", "fr")
    status = localize("Couverture", "Coverage", language)
    print(f"{status}: {result['coverage']} · {result['verdict']} · "
          f"{result['counts'].get('files', 0)} {phrase('fichiers', 'files')} · {len(result['findings'])} {phrase('indicateurs', 'findings')}")
    return 0 if result["coverage"] == "complete" else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(2)
