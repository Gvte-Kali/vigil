---
layout: reference
title: "First antivirus scan"
permalink: /en/getting-started/antivirus/
translation_key: premiers-pas-antivirus
nav_order: 2
parent: "Getting started"
---
# First antivirus scan

A standalone antivirus scan **does not require a case**.

1. Prepare a disposable USB drive and non-essential files; check `vigil doctor` and signature status.
2. Launch `vigil gui` or `vigil tui`, then **Quick actions → Antivirus**.
3. Identify the source by port, capacity and partitions; verify a **read-only** mount under `/investigation`.
4. Choose **Standard** (ClamAV, targeted YARA, scripts, Office/macros, PDF, LNK) or **Deep** (wider YARA, targeted entropy, local SHA-256 reputation and optional signature checks).
5. Read both the **verdict and coverage**. Missing optional engines, limits or unreadable files must be disclosed.
6. Save the PDF report, unmount in Vigil and confirm restoration before disconnecting the drive.

## Five verdicts

| Verdict | Meaning |
|---|---|
| No threats detected | No threat identified in the content examined |
| Suspicious findings | Indicators requiring review |
| Threats detected | Engine or signature detection |
| Incomplete analysis | Part of the scope was not examined |
| Device blocked | A protective control prevented inspection |

**Important:** ClamAV may finish even if overall coverage remains partial. `vigil antivirus scan /path` is a **direct path scan**, not the consolidated USB workflow.

See [ClamAV and YARA]({{ '/en/features/antivirus/' | relative_url }}).
