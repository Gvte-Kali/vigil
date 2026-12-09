"""Render a PDF from the saved evidence workflow, without opening the source."""

import io
import json
import os
from pathlib import Path
from uuid import uuid4
from xml.sax.saxutils import escape

from . import storage, workflows
from .history import case_events
from .destination import writable_destination
from .report_settings import get_report_language, resolve_language


def create_report(state, case_id, run_id, directory, *, language=None, interface=None):
    try:
        from reportlab.lib import colors
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer
    except ImportError as error:
        raise ValueError("PDF generation requires ReportLab") from error

    run = workflows.show_run(state, case_id, run_id)
    if run["status"] == "running":
        raise ValueError("cannot report an unfinished workflow")
    language = resolve_language({"report_language": get_report_language()}, explicit=language, interface=interface)
    styles = getSampleStyleSheet()

    def tr(french, english):
        return french if language == "fr" else english


    def paragraph(value, style="BodyText"):
        return Paragraph(escape(str(value)), styles[style])

    title = tr("Vigil - Entropie de Shannon", "Vigil - Shannon entropy")
    story = [paragraph(title, "Title")]
    for label, value in (
        (tr("Affaire", "Case"), case_id), (tr("Exécution", "Run"), run_id), ("Source", run["source_id"]),
        ("SHA-256", run["inventory_sha256"] or "-"),
        (tr("Instantané", "Snapshot"), run["snapshot_id"]), (tr("Moteur", "Engine"), f'{run["engine"]} v{run["engine_version"]}'),
        (tr("Opérateur", "Operator"), run["operator"]), (tr("Début", "Started"), run["started_at"]), (tr("Fin", "Ended"), run["ended_at"]),
        (tr("État", "Status"), run["status"]), (tr("Fichiers prévus", "Planned files"), run["planned"]),
        (tr("Couverture de l’inventaire", "Inventory coverage"), run["parameters"]["inventory_status"]),
        (tr("Octets de l’échantillon", "Sample bytes"), run["parameters"]["sample_bytes"] or tr("fichier entier", "entire file")),
        ("Diagnostic", run["diagnostic"] or "-"),
    ):
        story.append(paragraph(f"{label}: {value}"))
    story.append(paragraph(tr(
        "L’entropie décrit la distribution des octets. L’interprétation requiert des éléments complémentaires.",
        "Entropy describes byte distribution. Interpretation requires other evidence.",
    )))
    story.append(Spacer(1, 12))
    rows = [[tr("Chemin relatif", "Relative path"), tr("État", "Status"),
             tr("Octets / taille", "Bytes / size"), tr("Bits/octet", "Bits/byte")]]
    for finding in run["findings"]:
        path = f'{finding["partition_id"]}/{finding["path"]}'
        explanation = finding["state"]
        if finding.get("evidence_sha256"):
            path += f' · SHA-256 {finding["evidence_sha256"]}'
        if finding["diagnostic"]:
            explanation += f': {finding["diagnostic"]}'
        rows.append([
            paragraph(path), paragraph(explanation),
            paragraph(f'{finding["bytes_read"]} / {finding["size"]}'),
            "-" if finding["value"] is None else f'{finding["value"]:.5f}',
        ])
    story.append(LongTable(rows, colWidths=[222, 125, 75, 58], repeatRows=1, style=[
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#cdebf0")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    if run["qualifications"]:
        story.append(paragraph("Qualifications", "Heading2"))
        for item in run["qualifications"]:
            story.append(paragraph(f'{item["time"]}  {item["operator"]}: {item["assessment"]}'))
            if item["evidence_id"]:
                story.append(paragraph(f'{tr("Preuve", "Evidence")}: {item["evidence_id"]}'))

    stream = io.BytesIO()
    SimpleDocTemplate(stream, title=title).build(story)
    return publish_pdf(stream, directory, f"entropy-{run_id}.pdf")


def publish_pdf(stream, directory, name):
    directory = writable_destination(directory).path
    temp = f".vigil-report-{uuid4().hex}"
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        writable_destination(directory, fd=fd)
        temporary = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
        try:
            with os.fdopen(temporary, "wb") as file:
                file.write(stream.getbuffer())
                file.flush()
                os.fsync(file.fileno())
            os.link(temp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        finally:
            os.unlink(temp, dir_fd=fd)
    finally:
        os.close(fd)
    return Path(directory) / name


def create_case_pdf(state, case_id, directory, *, evidence_id=None, language=None, interface=None):
    """Report persisted case data and findings without reading any evidence source."""
    try:
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate
    except ImportError as error:
        raise ValueError("PDF generation requires ReportLab") from error

    language = resolve_language({"report_language": get_report_language()}, explicit=language, interface=interface)
    styles = getSampleStyleSheet()

    def tr(fr, en):
        return fr if language == "fr" else en

    with storage.database(state) as connection:
        case = dict(storage.require_active_case(connection, case_id))
        evidence = [dict(row) for row in connection.execute(
            "SELECT id, path, size, sha256 FROM evidence WHERE case_id = ? ORDER BY id", (case_id,),
        )]
        events = case_events(connection, case_id, limit=None)
        from .workflow_selection import case_selection

        if evidence_id is None:
            selected_runs = case_selection(connection, case_id)
        else:
            # Evidence-specific qualifications may point to a historical run.
            selected_runs = connection.execute(
                """SELECT id, NULL AS newer_attempt FROM workflow_runs
                   WHERE case_id = ? AND status <> 'running' ORDER BY started_at, id""", (case_id,),
            )
        saved_runs = [
            (workflows.show_run(state, case_id, row["id"], connection=connection), row["newer_attempt"])
            for row in selected_runs
        ]

    selected = None
    if evidence_id is not None:
        selected = next((row for row in evidence if row["id"] == evidence_id), None)
        if selected is None:
            raise ValueError("unknown evidence in this case")
        evidence = [selected]
    story = []

    def add(value, style="BodyText"):
        story.append(Paragraph(escape(str(value)), styles[style]))

    title = (tr("Vigil - Fiche de preuve", "Vigil - Evidence record") if selected else
             tr("Vigil - Rapport d’affaire", "Vigil - Case report"))
    add(title, "Title")
    add(f'{case["name"]} · {case_id}')
    add(tr("Données persistées uniquement. Les exécutions en cours sont exclues.",
           "Persisted data only. Running workflows are excluded."))
    if selected:
        add(tr("Constats associés par SHA-256 et taille. Qualifications liées par identifiant de preuve.",
               "Findings matched by SHA-256 and size. Qualifications linked by evidence ID."))
    add(tr("Preuves enregistrées", "Registered evidence"), "Heading2")
    for row in evidence:
        add(f'{row["id"]} · {row["path"]} · {row["size"]} B · SHA-256 {row["sha256"]}')
    add(tr("Exécutions et constats enregistrés", "Saved runs and findings"), "Heading2")
    for run, newer in saved_runs:
        findings = run["findings"]
        if selected:
            findings = [item for item in findings if
                        item.get("evidence_sha256") == selected["sha256"] and item["size"] == selected["size"]]
            if not findings and not any(item["evidence_id"] == evidence_id for item in run["qualifications"]):
                continue
        add(f'{run["id"]} · {run["engine"]} v{run["engine_version"]} · {run["status"]}', "Heading3")
        add(f'{run["operator"]} · {run["started_at"]} · {run["ended_at"]}')
        if newer:
            add(f'{tr("Tentative plus récente", "Newer attempt")} · {newer["id"]} · {newer["status"]}'
                f' · {newer["ended_at"]} · {newer["diagnostic"] or "—"}')
        add(f'{run["source_id"]} / {run["snapshot_id"]} · SHA-256 {run["inventory_sha256"] or "—"}')
        add(f'{tr("Fichiers prévus", "Planned files")} {run["planned"]} · {run["diagnostic"] or "—"}')
        add(f'{tr("Couverture", "Coverage")} {run["parameters"]["inventory_status"]} · '
            f'{tr("Octets de préfixe (0 = entier)", "Prefix bytes (0 = full)")} {run["parameters"]["sample_bytes"]}')
        for item in findings:
            value = "—" if item["value"] is None else f'{item["value"]:.5f} {item["unit"]}'
            add(f'{item["path"]} · {item["state"]} · {item["bytes_read"]}/{item["size"]} B · {value}'
                f' · {item["diagnostic"] or "—"}')
        for item in run["qualifications"]:
            if not selected or item["evidence_id"] == evidence_id:
                add(f'{item["time"]} · {item["operator"]} · {item["assessment"]}')
    add(tr("Journal de l’affaire", "Case audit"), "Heading2")
    for event in events:
        if selected:
            try:
                details = json.loads(event["details"])
            except (ValueError, RecursionError):
                continue
            if (not isinstance(details, dict)
                    or evidence_id not in (details.get("evidence_id"),
                                           event.get("provenance", {}).get("workflow_evidence_id"))):
                continue
        add(f'{event["timestamp"]} · {event["operator"]} · {event["action"]} · {event["details"]}')
        if event.get("provenance"):
            add(f'{tr("Provenance", "Provenance")} · {event["provenance"]}')
    stream = io.BytesIO()
    SimpleDocTemplate(stream, title=title).build(story)
    return publish_pdf(stream, directory, f'{"evidence" if selected else "case"}-{uuid4().hex}.pdf')


def create_plan_pdf(state, case_id, plan, directory, *, interface=None):
    """Consolidate all persisted steps of one finished plan, including partial runs."""
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate
    language = resolve_language({"report_language": get_report_language()}, interface=interface)
    def tr(fr, en):
        return fr if language == "fr" else en
    styles = getSampleStyleSheet()
    story = []
    def add(value, style="BodyText"):
        story.append(Paragraph(escape(str(value)), styles[style]))
    with storage.database(state) as connection:
        case = storage.require_active_case(connection, case_id)
        events = case_events(connection, case_id, limit=None)
        records = []
        for event in events:
            if event["action"] != "workflow.plan.finish":
                continue
            details = json.loads(event["details"])
            if details.get("id") == plan:
                records.append(details)
        if len(records) != 1:
            raise ValueError("unknown or ambiguous finished workflow plan")
        result = records[0]
        runs = [workflows.show_run(state, case_id, step["run_id"], connection=connection)
                for step in result["steps"]]
        name = case["name"]
    title = tr("Vigil - Rapport consolidé de workflow", "Vigil - Consolidated workflow report")
    add(title, "Title")
    add(f'{name} · {case_id} · {plan}')
    add(f'{result["preset_id"]} · v{result["revision"]} · {result["status"]}')
    add(tr("Étapes enregistrées uniquement ; une étape absente ne constitue pas un résultat négatif.",
           "Persisted steps only; a missing step is not a negative finding."))
    for index, run in enumerate(runs, 1):
        add(f'{index} · {run["engine"]} v{run["engine_version"]} · {run["status"]}', "Heading2")
        add(f'{run["id"]} · {run["operator"]} · {run["started_at"]} / {run["ended_at"]}')
        add(f'{run["source_id"]} / {run["snapshot_id"]} · SHA-256 {run["inventory_sha256"] or "—"}')
        add(f'{tr("Paramètres", "Parameters")}: {run["parameters"]}')
        add(f'{tr("Fichiers prévus", "Planned files")}: {run["planned"]} · {run["diagnostic"] or "—"}')
        for item in run["findings"]:
            value = "—" if item["value"] is None else f'{item["value"]:.5f} {item["unit"]}'
            add(f'{item["partition_id"]}/{item["path"]} · {item["state"]} · '
                f'{item["bytes_read"]}/{item["size"]} B · {value} · {item["diagnostic"] or "—"}')
        for item in run["qualifications"]:
            add(f'{item["time"]} · {item["operator"]} · {item["assessment"]}')
    add(tr("Une entropie élevée ne prouve ni chiffrement ni malveillance.",
           "High entropy does not prove encryption or maliciousness."))
    stream = io.BytesIO()
    SimpleDocTemplate(stream, title=title).build(story)
    return publish_pdf(stream, directory, f"workflow-{plan}.pdf")
