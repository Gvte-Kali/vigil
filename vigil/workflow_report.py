"""Render a PDF from the saved evidence workflow, without opening the source."""

import io
import os
from pathlib import Path
from uuid import uuid4
from xml.sax.saxutils import escape

from . import workflows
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
    directory = writable_destination(directory).path
    name = f"entropy-{run_id}.pdf"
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
