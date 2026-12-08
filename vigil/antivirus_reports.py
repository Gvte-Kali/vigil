"""Consolidated antivirus reports and the shared report catalogue."""
import argparse
from dataclasses import dataclass
from datetime import datetime
import importlib.util
import json
import os
from pathlib import Path
import re
import tempfile


try:
    from .av_correlation import clamav_detection, correlated_files, recorded_indicators
except ImportError:
    from av_correlation import clamav_detection, correlated_files, recorded_indicators

if not __package__:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vigil.report_settings import read_system_config, report_language_scope

METADATA = "antivirus-report.json"


def report_name(value, started):
    name = value.strip() or datetime.fromisoformat(started).strftime("rapport_antivirus_%Y-%m-%d_%H-%M-%S")
    if (name in {".", ".."} or name.startswith(".") or any(c in name for c in "/\\")
            or any(ord(c) < 32 or ord(c) == 127 for c in name)):
        raise ValueError("Nom de rapport invalide / Invalid report name")
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    if len(os.fsencode(name)) > 240:
        raise ValueError("Nom de rapport trop long / Report name too long")
    return name


def read_json(path):
    try:
        if path.is_symlink():
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


VERDICT_LABELS = {
    "clean": ("Aucune menace détectée", "No threats detected"),
    "clean_reserves": ("Aucune menace détectée — réserves", "No threats detected — with limitations"),
    "suspicious": ("Suspect", "Suspicious"),
    "threat": ("Infecté — menaces détectées", "Infected — threats detected"),
    "indeterminate": ("Indéterminé", "Undetermined"),
    "incomplete": ("Analyse incomplète", "Incomplete analysis"),
    "blocked": ("Périphérique bloqué", "Device blocked"),
}
EXECUTION_LABELS = {
    "success": ("Terminé avec succès", "Completed successfully"),
    "warnings": ("Terminé avec avertissements", "Completed with warnings"),
    "failed": ("Échec", "Failed"),
    "not_run": ("Non exécuté", "Not run"),
    "unavailable": ("Non disponible", "Unavailable"),
}
COVERAGE_LABELS = {
    "complete": ("Complète selon le profil", "Complete for the profile"),
    "limited": ("Limitée", "Limited"),
    "incomplete": ("Incomplète", "Incomplete"),
    "not_evaluated": ("Non évaluée", "Not evaluated"),
}


def clamav_signal(signature):
    if signature.startswith("Heuristics.Encrypted."):
        return "encrypted"
    if re.search(r"eicar|^Test[.-]", signature, re.I):
        return "test"
    if re.search(r"(?:^|\.)(?:PUA|HackTool|Tool)\.", signature, re.I):
        return "tool"
    return "threat"


def scan_summary(run, scan_status, operation_status, *, requires_triage=True):
    logs = sorted(path for path in run.glob("clamav_*.log") if path.is_file() and not path.is_symlink())
    issues = []
    issue_labels = {}

    def issue(french, english, count=None):
        suffix = "" if count is None else f": {count}"
        issue_labels[len(issues)] = (french + suffix, english + suffix)
        issues.append(f"{french} / {english}{suffix}")

    execution_ok = False
    empty_files = set()
    threat_paths = set()
    threats = scanned = completed = encrypted_alerts = test_alerts = tool_alerts = 0
    codes = []
    engine_warnings = False
    for log in logs:
        scanned_count = infected_count = None
        signals = {key: set() for key in ("encrypted", "test", "tool", "threat")}
        summary = False
        with log.open(encoding="utf-8", errors="replace", newline="\n") as stream:
            for raw in stream:
                line = raw.removesuffix("\n").removesuffix("\r")
                if line.startswith("Vigil ClamAV metadata: "):
                    continue
                if not summary and line.startswith("/") and line.endswith(": Empty file"):
                    empty_files.add(line.removesuffix(": Empty file"))
                    continue
                if line.strip() == "----------- SCAN SUMMARY -----------":
                    summary = True
                if summary and (match := re.fullmatch(r"Scanned files:\s*(\d+)", line)):
                    scanned_count = int(match[1])
                if summary and (match := re.fullmatch(r"Infected files:\s*(\d+)", line)):
                    infected_count = int(match[1])
                if detection := clamav_detection(line):
                    filename, signature = detection
                    signals[clamav_signal(signature)].add(filename)
                if re.match(r"^(?:LibClamAV )?WARNING\b", line, re.I):
                    engine_warnings = True
                if (not line.endswith(": OK") and re.search(
                        r"^(?:LibClamAV )?(?:ERROR|WARNING)\b|\b(?:skipped|ignored|limit exceeded|encrypted)\b| ERROR$",
                        line, re.I)):
                    issues.append(line)
        # Every non-encryption ClamAV detection is actionable, including
        # test signatures and potentially unsafe tools. Keep their descriptive
        # categories separate, but do not downgrade the global verdict.
        actionable = signals["threat"] | signals["test"] | signals["tool"]
        threat_paths.update(actionable)
        encrypted_only = signals["encrypted"] - actionable
        threats += max(len(actionable), (infected_count or 0) - len(encrypted_only))
        encrypted_alerts += len(signals["encrypted"])
        test_alerts += len(signals["test"])
        tool_alerts += len(signals["tool"])
        if scanned_count is not None and infected_count is not None:
            completed += 1
            scanned += scanned_count
    if encrypted_alerts:
        issue("Archives chiffrées non inspectées", "Encrypted archive alerts", encrypted_alerts)
    try:
        counts = [tuple(map(int, line.split())) for line in (run / "scan-coverage.tsv").read_text().splitlines()]
        expected = None if any(total < 0 for total, _ in counts) else sum(total for total, _ in counts)
        if expected is None:
            issue("Inventaire partiel", "Incomplete file inventory.")
        codes = [code for _, code in counts]
        execution_ok = bool(logs) and completed == len(logs) == len(counts) and all(code in {0, 1} for _, code in counts)
        if len(counts) != len(logs) or any(code not in {0, 1} for _, code in counts):
            issue("Sortie ClamAV incomplète ou en erreur", "Incomplete or failed ClamAV output.")
        unexplained = expected - scanned - len(empty_files) if expected is not None else None
        if unexplained is not None and unexplained > 0:
            issue("Écart inexpliqué inventaire/scan", "Unexplained inventory to scan gap", unexplained)
        if any(code == 1 for _, code in counts) and not (threats or encrypted_alerts or test_alerts or tool_alerts):
            issue("Menace signalée sans total cohérent", "Threat reported without a consistent count.")
    except (OSError, ValueError):
        expected = None
        issue("Comptage de couverture indisponible", "Coverage counts unavailable.")
    try:
        options = (run / "scan-options.txt").read_text()
    except OSError:
        options = ""
    if "--scan-archive=no" in options:
        issue("Contenu des archives exclu", "Archive contents excluded.")
    clamav = {
        "execution": ("warnings" if engine_warnings else "success") if execution_ok else
                     ("failed" if logs or codes or scan_status not in {0, 125} else "not_run"),
        "coverage": ("limited" if issues else "complete") if execution_ok else
                    ("incomplete" if logs or codes else "not_evaluated"),
        "return_codes": codes, "threats": threats, "test_alerts": test_alerts,
        "tool_alerts": tool_alerts, "encrypted_alerts": encrypted_alerts,
        "issues": list(issues),
    }
    triage = read_json(run / "usb-triage.json")
    counts_present = triage is not None and all(
        type(triage.get(key)) is int for key in ("baseline_count", "after_count", "new_count", "hid_count")
    )
    if requires_triage and (not counts_present or triage.get("block_fail_count")):
        issue("Triage USB incomplet", "Incomplete USB triage.")
    if not counts_present:
        triage = None
    if scan_status:
        issue("Code du script ClamAV", "ClamAV script exit", scan_status)
    if operation_status:
        issue("Code de l’opération", "Workflow exit", operation_status)
    if completed != len(logs):
        issue("Résumé ClamAV manquant", "Missing ClamAV summary.")
    enrichment = read_json(run / "scan-enrichment.json")
    profile_file = run / "scan-profile.txt"
    profile = (profile_file.read_text(encoding="utf-8").strip()
               if profile_file.is_file() and not profile_file.is_symlink() else "legacy")
    if profile != "legacy" and enrichment is None:
        issue("Analyse complémentaire absente", "Additional analysis missing.")
    findings = []
    coverage = "complete"
    if enrichment:
        if enrichment.get("profile") not in {"standard", "deep"}:
            issue("Profil antivirus invalide", "Invalid antivirus profile.")
        else:
            profile = enrichment["profile"]
        findings = enrichment.get("findings", [])
        if not isinstance(findings, list):
            findings = []
            issue("Résultats complémentaires invalides", "Invalid enrichment results.")
        else:
            findings = [item for item in findings[:250] if isinstance(item, dict)]
        coverage = enrichment.get("coverage", "partial")
        if coverage != "complete":
            issues.extend(str(item)[:200] for item in enrichment.get("coverage_issues", [])[:40])
            if not enrichment.get("coverage_issues"):
                issue("Couverture antivirus complémentaire incomplète", "Incomplete additional scan coverage.")
    if any(item.get("severity") == "uninspected" for item in findings):
        issue("Fichiers chiffrés ou non inspectés", "Encrypted or uninspected files.")
    yara = (enrichment or {}).get("yara_status")
    if not yara:
        engine = ((enrichment or {}).get("engines") or {}).get("yara")
        yara = {"execution": "success" if engine == "ok" else ("failed" if engine else "not_run"),
                "coverage": "complete" if engine == "ok" else "not_evaluated"}
    additional = {
        "execution": ("warnings" if coverage != "complete" else "success") if enrichment else "not_run",
        "coverage": ("limited" if coverage != "complete" else "complete") if enrichment else "not_evaluated",
    }
    coverage = ("incomplete" if not execution_ok else "limited" if issues or coverage != "complete"
                or yara["coverage"] in {"limited", "incomplete"} or yara["execution"] in {"failed", "unavailable"}
                else "complete")
    status = "failed" if not completed else "complete" if execution_ok and coverage == "complete" else "partial"
    suspicious = tool_alerts or any(item.get("severity") == "suspicious" for item in findings)
    additional_threats = {str(item.get("path", "")) for item in findings if item.get("severity") == "threat"}
    total_threats = threats + len(additional_threats - threat_paths)
    verdict = ("threat" if total_threats
               else "suspicious" if suspicious
               else "indeterminate" if not execution_ok
               else "clean_reserves" if coverage != "complete"
               else "clean")
    return {"schema_version": 2, "execution_status": "complete" if execution_ok else "failed",
            "status": status, "verdict": verdict, "profile": profile, "coverage": coverage,
            "clamav": clamav, "yara": yara, "additional": additional, "suspicions": int(tool_alerts) +
                sum(item.get("severity") == "suspicious" for item in findings),
            "enrichment": enrichment, "findings": findings,
            "threats": total_threats if completed or total_threats else None, "scanned": scanned,
            "expected": expected, "empty_files": len(empty_files), "encrypted_alerts": encrypted_alerts,
            "issues": issues, "issue_labels": issue_labels, "logs": logs, "triage": triage}


def publish_report(run, name, started, user, project, generator, scan_status, operation_status, *,
                   requires_triage=True, report_language=None):
    if run.resolve() != run.absolute() or run.resolve().is_relative_to("/investigation"):
        raise ValueError("Invalid antivirus report directory")
    summary = scan_summary(run, scan_status, operation_status, requires_triage=requires_triage)
    name = report_name(name, started)
    summary["report_name"] = name
    summary["correlations"] = correlated_files(recorded_indicators(summary["logs"], summary["enrichment"]))
    target = run / name
    metadata = {"schema_version": summary["schema_version"], "clamav": summary["clamav"],
                "yara": summary["yara"], "additional": summary["additional"], "name": name, "started": started, "status": summary["status"],
                "verdict": summary["verdict"], "profile": summary["profile"],
                "coverage": summary["coverage"], "threats": summary["threats"], "suspicions": summary["suspicions"],
                "correlations": summary["correlations"]}
    with tempfile.TemporaryDirectory(prefix=".antivirus-", dir=run) as directory:
        staged = Path(directory)
        pdf, index = staged / "report.pdf", staged / METADATA
        with report_language_scope(read_system_config(), explicit=report_language) as language:
            metadata["report_language"] = language
            generator(pdf, run, summary, started, user, project)
        index.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
        for file in (pdf, index):
            with file.open("rb") as stream:
                os.fsync(stream.fileno())
        os.link(pdf, target)
        try:
            os.link(index, run / METADATA)
        except OSError:
            target.unlink()
            raise
    return target, summary["status"]


@dataclass(frozen=True)
class AntivirusReport:
    path: Path
    started: datetime | None
    status: str
    threats: int | None
    verdict: str = "unknown"

    @property
    def timestamp(self):
        return self.started.timestamp() if self.started else float("-inf")

    def date_label(self):
        return self.started.astimezone().strftime("%Y-%m-%d %H:%M:%S") if self.started else "—"

    def result_label(self, tr):
        if self.verdict in VERDICT_LABELS:
            return tr(*VERDICT_LABELS[self.verdict])
        if self.status == "failed":
            return tr("Échec", "Failed")
        if self.status == "partial":
            return tr("Scan incomplet", "Incomplete scan")
        if self.status == "complete" and self.threats is not None:
            return tr(f"{self.threats} menace(s)", f"{self.threats} threat(s)")
        return tr("Résultat inconnu", "Unknown result")


def antivirus_reports(state):
    from .reporting import case_pdf_reports
    from .storage import case_storage_directory, database, find_antivirus_case

    with database(state) as connection:
        case = find_antivirus_case(connection)
    if not case:
        return []
    root = case_storage_directory(state, case)
    rows, runs = [], set()
    for run in root.glob("scan-*"):
        if run.is_symlink() or not run.is_dir():
            continue
        data = read_json(run / METADATA)
        if not data:
            continue
        try:
            started = datetime.fromisoformat(data["started"])
            name = report_name(data["name"], data["started"])
            if name != data["name"] or started.tzinfo is None:
                continue
            target = run / name
            threats, status = data.get("threats"), data["status"]
            if (target.is_file() and not target.is_symlink() and status in {"complete", "partial", "failed"}
                    and (threats is None or type(threats) is int and threats >= 0)):
                verdict = data.get("verdict", "unknown")
                if verdict not in VERDICT_LABELS:
                    verdict = "unknown"
                rows.append(AntivirusReport(target, started, status, threats, verdict))
                runs.add(run.name)
        except (KeyError, TypeError, ValueError):
            continue
    for path in case_pdf_reports(state, case):
        if path.parent.name in runs or not path.name.startswith("rapport_clamav_"):
            continue
        started = None
        if match := re.search(r"_(\d{2}-\d{2}-\d{4}_\d{2}h\d{2}m\d{2}s)\.pdf$", path.name):
            try:
                started = datetime.strptime(match[1], "%d-%m-%Y_%Hh%Mm%Ss")
            except ValueError:
                pass
        rows.append(AntivirusReport(path, started, "unknown", None))
    return sorted(rows, key=lambda row: (-row.timestamp, row.path.name.casefold()))


def delete_antivirus_report(state, selected):
    """Remove a catalogue PDF and its case copy without removing scan records."""
    from .report_copies import report_copy_lock, report_sources
    from .storage import case_storage_directory, database, find_antivirus_case

    if not any(row.path == selected for row in antivirus_reports(state)):
        raise ValueError("Rapport introuvable / Report unavailable")
    with database(state) as connection:
        case = find_antivirus_case(connection)
    if not case:
        raise ValueError("Rapport introuvable / Report unavailable")
    custody = case_storage_directory(state, case)
    copies = custody / "rapports"
    paths = {selected}
    with report_copy_lock(custody):
        for group, directory in report_sources(custody, custody / "projet-v1"):
            origin = directory / selected.name
            mirror = copies / group / selected.name
            if selected in {origin, mirror}:
                paths.update((origin, mirror))
        for path in paths:
            if not path.is_relative_to(custody) or path.resolve() != path or (
                    path.exists() and not path.is_file()):
                raise ValueError("Chemin de rapport non sûr / Unsafe report path")
        if not selected.is_file():
            raise ValueError("Rapport introuvable / Report unavailable")
        staging = Path(tempfile.mkdtemp(prefix=".delete-report-", dir=custody))
        staged = []
        try:
            for index, path in enumerate(sorted(paths)):
                if path.is_file():
                    target = staging / str(index)
                    path.rename(target)
                    staged.append((target, path))
        except OSError:
            for target, path in reversed(staged):
                target.rename(path)
            staging.rmdir()
            raise
        for target, _ in staged:
            target.unlink()
        staging.rmdir()


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    name = sub.add_parser("name")
    name.add_argument("started")
    name.add_argument("value")
    publish = sub.add_parser("publish")
    publish.add_argument("run", type=Path)
    publish.add_argument("name")
    publish.add_argument("started")
    publish.add_argument("operator")
    publish.add_argument("project")
    publish.add_argument("scan_status", type=int)
    publish.add_argument("operation_status", type=int)
    publish.add_argument("--no-triage", action="store_true")
    publish.add_argument("--report-language", choices=("fr", "en"))
    args = parser.parse_args()
    if args.command == "name":
        print(report_name(args.value, args.started))
        return 0
    generator = Path(__file__).resolve().parents[1] / "scripts/pdf/vigil_pdf.py"
    spec = importlib.util.spec_from_file_location("vigil_pdf", generator)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if __package__:
        from .progress import LiveActivity, duration
        from .terminal_panels import activity_dashboard, result_panel, phrase
    else:
        from progress import LiveActivity, duration
        from terminal_panels import activity_dashboard, result_panel, phrase

    with LiveActivity("report", dashboard=activity_dashboard("VIGIL / PDF"), formatter=lambda state, elapsed, dots: (
            None, f"{phrase('Rapport PDF', 'PDF report')}{dots} | {phrase('durée', 'elapsed')} {duration(elapsed)}")) as progress:
        target, status = publish_report(args.run, args.name, args.started, args.operator, args.project,
                                        module.build_antivirus_report, args.scan_status, args.operation_status,
                                        requires_triage=not args.no_triage, report_language=args.report_language)
        progress.outcome({"complete": "Completed", "partial": "Partial", "failed": "Failed"}[status])
    language = os.environ.get("VIGIL_LANG")
    summary = read_json(args.run / METADATA)
    en = language == "en"
    rows = [(label, EXECUTION_LABELS[summary[key]["execution"]][en]) for label, key in (
        ("ClamAV", "clamav"), ("YARA", "yara"),
        ("Additional checks" if en else "Contrôles complémentaires", "additional"))]
    rows.extend([
        ("Threats" if en else "Menaces", summary["threats"] if summary["threats"] is not None else "—"),
        ("Suspicious indicators" if en else "Indicateurs suspects", summary["suspicions"]),
        ("Coverage" if en else "Couverture", COVERAGE_LABELS[summary["coverage"]][en]),
        ("Verdict", VERDICT_LABELS[summary["verdict"]][en]),
        ("Report" if en else "Rapport", str(target)),
    ])
    correlations = summary.get("correlations", [])
    rows.append(("Cross-engine correlated files" if en else "Fichiers avec concordances inter-moteurs", len(correlations)))
    if os.environ.get("VIGIL_AV_STEP_WORKFLOW") == "1":
        try:
            from .render_client import workflow_event
        except ImportError:
            from render_client import workflow_event
        workflow_event("summary", rows=[[key, str(value)] for key, value in rows])
    # Keep the existing literal result in terminal diagnostics even with a
    # renderer; it remains useful for archived execution logs.
    result_panel("VIGIL / RESULT", rows)
    if correlations:
        result_panel("VIGIL / CORRELATION", [(row["path"], ", ".join(row["engines"]))
                                            for row in correlations[:10]])
        if len(correlations) > 10:
            print(f"{len(correlations) - 10} " + ("additional entries in report metadata" if en else "entrées supplémentaires dans les métadonnées du rapport"))
    return 0 if status == "complete" else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from error
