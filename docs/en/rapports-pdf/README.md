---
layout: reference
title: "PDF reports"
permalink: /en/rapports-pdf/
translation_key: rapports-pdf
nav_order: 13
redirect_from:
  - /en/rapports-pdf/README.html
  - /en/rapports-pdf/README/
---

# Read Vigil reports

Analysis modules use the shared `scripts/pdf/vigil_pdf.py` generator based on ReportLab. On a site installation, PDFs are typically stored in `/opt/vigil/rapports/`. Some are also linked to individual cases or runs.

## How to read a report

1. **Cover:** check the organization, logo, operator, context and date.
2. **Scope:** identify the source and operations actually performed.
3. **Statistics:** distinguish examined files, skipped items, errors and detections.
4. **Detailed results:** review paths and checksums when provided.
5. **Conclusion:** “no detections” never proves that content is harmless.

Consolidated reports combine multiple sections with a table of contents. Large inventories have their detail in SQLite/TSV and generally only a summary in the PDF.

## Report types

| Category | `--kind` |
|---|---|
| Files | `images`, `videos`, `audio`, `office`, `archives`, `crypto`, `entropy`, `bigfiles` |
| Inventory | `census`, `formataudit` |
| Antivirus and USB | `clamav`, `usbhid` |
| Audit | `custody` |
| Multi-section report | `multi` |

## Advanced usage

Generate a PDF from previously produced JSON:

```bash
python3 /opt/vigil/scripts/pdf/vigil_pdf.py \
  --kind images --json /path/result.json \
  --user "Operator" --project "Case" --dir /path/reports
```

ClamAV supports `--log` and consolidated reports accept repeated `--section` arguments. See `--help` for `--comment`, `--config-dir`, `--fname-prefix` and others. The Graphite website theme does not style PDF output.

## Report language

Reports created from the GUI or TUI inherit the interface language at the start of the operation (`VIGIL_LANG=fr` or `VIGIL_LANG=en`). Report headings, summaries and labels are localized, while original paths, checksums, collected observations and technical logs remain unchanged. For standalone generation, set `VIGIL_LANG=en` before the command to request an English report.
