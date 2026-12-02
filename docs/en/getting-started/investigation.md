---
layout: reference
title: "First investigation"
permalink: /en/getting-started/investigation/
translation_key: premiers-pas-investigation
nav_order: 3
parent: "Getting started"
---
# First investigation

1. Choose an operator, then create and activate a case under **Investigation → Current case**.
2. Identify a test drive and mount it read-only.
3. Inspect metadata and register evidence.
4. Verify the preserved copy and its **SHA-256** digest.
5. Run available analysis; record warnings, errors and skipped files.
6. Read the report, export the case, verify its archive and unmount the drive.

## CLI equivalent for initial steps

```bash
vigil cases create "Test case" --operator "Analyst"
vigil cases list
vigil evidence add CASE_ID /path/test-file --operator "Analyst"
vigil evidence list CASE_ID
vigil cases export --help
```

Replace `CASE_ID` with the actual returned identifier. Always keep source and destination separate. See [Cases and evidence]({{ '/en/features/cases/' | relative_url }}).
