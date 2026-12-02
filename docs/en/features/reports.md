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
