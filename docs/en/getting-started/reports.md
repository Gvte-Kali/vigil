---
layout: reference
title: "Read and export a report"
permalink: /en/getting-started/reports/
translation_key: premiers-pas-rapports
nav_order: 4
parent: "Getting started"
---
# Read and export a report

1. **Context:** identify media, operator, case or session and date.
2. **Scope:** check profile, engines actually executed and skipped files.
3. **Verdict:** distinguish no threats found, suspicious items, detections and incomplete analysis.
4. **Audit:** retain PDF, JSON, logs and hashes where available.

PDFs are usually under `/opt/vigil/rapports` on a site installation; some are case-linked. User-mode installations may use XDG paths.

For case export, run `vigil cases export --help`; to verify an archive, `vigil cases verify-archive --help`. SHA-256 compares contents but does not independently prove their origin.

See [Reports and exports]({{ '/en/features/reports/' | relative_url }}).
