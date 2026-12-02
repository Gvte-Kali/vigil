---
layout: reference
title: "Cases and evidence"
permalink: /en/features/cases/
translation_key: fonctions-affaires
nav_order: 3
parent: "Features"
---
# Cases and evidence

## What does it do?

A case links operator, evidence, analysis, hashes and reports. Standalone antivirus scans do not require a case.

## How to use it

In **Investigation → Current case**, create and activate a case, then register evidence and verify preserved copies.

```bash
vigil cases create "Test case" --operator "Analyst"
vigil cases list
vigil evidence add CASE_ID /path/evidence --operator "Analyst"
vigil evidence list CASE_ID
vigil evidence verify --help
```

## Results and precautions

A case with verifiable integrity records. Use the actual ID from `cases create`. Do not merge unrelated `cases.sqlite` databases without validation. SHA-256 does not prove authenticity.
