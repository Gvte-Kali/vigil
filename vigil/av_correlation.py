"""Read-only projection of recorded antivirus indicators, keyed by exact path."""
from collections import defaultdict

ALIASES = {"clamav": "ClamAV", "yara": "YARA", "pdfid": "PDF", "pdf": "PDF",
           "lnkparse3": "LNK", "lnk": "LNK", "oletools": "Office", "office": "Office"}


def engine_name(tool):
    return ALIASES.get(str(tool).casefold(), str(tool))


def correlated_files(findings):
    """Only independent actionable engines; no inferred infection or path normalization."""
    grouped = defaultdict(set)
    for item in findings:
        if not isinstance(item, dict):
            continue
        path, tool = item.get("path"), item.get("tool")
        if isinstance(path, str) and path and tool and item.get("severity") in {"threat", "suspicious"}:
            grouped[path].add(engine_name(tool))
    return [{"path": path, "engines": sorted(engines, key=str.casefold)}
            for path, engines in sorted(grouped.items()) if len(engines) > 1]


def clamav_detection(line):
    """Parse one engine record without rewriting its evidence path."""
    if line.startswith("Vigil ClamAV metadata: ") or not line.endswith(" FOUND"):
        return None
    path, separator, signature = line[:-6].rpartition(": ")
    if separator and path and signature:
        return path, signature
    return None


def recorded_indicators(logs, enrichment):
    for log in logs:
        with log.open(encoding="utf-8", errors="replace", newline="\n") as stream:
            for raw in stream:
                detection = clamav_detection(raw.removesuffix("\n").removesuffix("\r"))
                if detection:
                    path, signature = detection
                    yield {"path": path, "tool": "ClamAV", "code": signature,
                           "severity": "uninspected" if signature.startswith("Heuristics.Encrypted.") else "threat"}
    for record in (enrichment or {}).get("findings", []):
        if isinstance(record, dict):
            yield record
