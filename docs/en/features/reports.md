---
layout: reference
title: "Reports and exports"
permalink: /en/features/reports/
translation_key: fonctions-rapports
nav_order: 5
parent: "Features"
---
# Reports and exports

## What does it do?

Record operation scope, findings, engines, warnings and coverage limitations, and preserve a shareable account.

## How to use it

Read the consolidated Vigil report from the case or session. For site installs, PDFs are usually under `/opt/vigil/rapports`.

```bash
vigil cases export --help
vigil cases verify-archive --help
```

Export cases to separate storage and verify archives before transfer.

## Results and precautions

Keep the PDF **together with** JSON, TSV, logs and other outputs when available. PDF alone does not certify evidence origin or integrity. [Read a report]({{ '/en/getting-started/reports/' | relative_url }}).


## Folder trees and detection layout

PDF reports show census directories and ClamAV scan targets as a **printable tree**, making hierarchy clear without repeating entire paths. Misleading-extension and file-format audit tables wrap long text inside cells. YARA findings display rule names separately from origin details; original paths and technical values remain available in structured analysis output.

## Read the PDF

- The A4 cover identifies the report, organization, operator, case and date.
  The antivirus cover presents the verdict and scope with space for handwritten notes.
- The clickable contents and PDF bookmarks lead to the executive summary,
  analysis sections and sign-off. The header includes the Vigil logo and
  the configured organization logo.
- Antivirus cards bring together findings for each path. Classification
  uses symbols and labels that remain legible in grayscale. The engine
  table separates availability, execution and coverage. The appendix
  retains an index by engine. A misleading extension is displayed from
  apparent to detected format.
- Trees and charts use the supplied records. A census tree count applies
  to the directory itself. The report identifies display limits and
  structured analysis outputs remain the forensic reference.

Vigil embeds DejaVu where it is available on the host. Unicode coverage
depends on the glyphs included in the font. Debian and Parrot provide it
through `fonts-dejavu-core`.

From the repository, with ReportLab and Pillow available, generate three
fictional reports in each language:

```bash
python -m scripts.pdf.demo_reports --output /tmp/vigil-pdf-demo --files 84
```


### Operation presentation
Compatible interactive terminals display Rich panels and live counters. Embedded outputs retain progress events and technical logs remain available. Antivirus `--verbose` displays detailed results. The consolidated report groups findings by file, preserves classifications and separates coverage from verdict. A configured entity logo is displayed prominently on the cover.
