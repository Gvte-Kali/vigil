---
layout: reference
title: "Antivirus: ClamAV and YARA"
permalink: /en/features/antivirus/
translation_key: fonctions-antivirus
nav_order: 2
parent: "Features"
---
# Antivirus: ClamAV and YARA

## What does it do?

Find malware signatures and static indicators without executing media files.

| Check | Standard | Deep |
|---|:---:|:---:|
| ClamAV, targeted YARA and HID triage | Yes | Yes |
| Scripts, Office/macros, PDF and LNK shortcuts | Yes | Yes |
| Archives and suspicious formats | Yes | Yes |
| Wider YARA, entropy and local SHA-256 reputation | No | Yes |
| Optional Authenticode signature checks | No | Yes |

## How to use it

From **Quick actions → Antivirus**, choose the source and profile. For technical diagnostics:

```bash
vigil antivirus status
vigil antivirus yara list
vigil antivirus scan /authorized/path
```

`scan` directly scans a path and differs from the consolidated USB workflow. The YARA catalog supports local licensed rules: `vigil antivirus yara import rule.yar --profile deep`.

## Results and limitations

Read the verdict and coverage separately. `yara-python`, `oletools`, `LnkParse3`, PDFiD and `osslsigncode` are optional for different checks; their absence limits coverage. Encrypted archives and large files might not be fully examined. See [five verdicts]({{ '/en/getting-started/antivirus/' | relative_url }}).


## Antivirus inside an already mounted case

Under **Investigation → Current case → Analysis**, choose **Antivirus scan**, then **Standard** or **Deep**. Vigil verifies read-only mounts and runs ClamAV, YARA and the additional static checks on already mounted sources. This workflow **does not mount or unmount** anything. Results and the consolidated report are linked to the active case; the media remains mounted and must be unmounted separately. **Quick actions → Antivirus** keeps the standalone mount, scan and unmount workflow.


### Operation presentation
Compatible interactive terminals display Rich panels and live counters. Embedded outputs retain progress events and technical logs remain available. Antivirus `--verbose` displays detailed results. The consolidated report groups findings by file, preserves classifications and separates coverage from verdict. A configured entity logo is displayed prominently on the cover.
