---
layout: reference
title: "Security and limitations"
permalink: /en/help/security/
translation_key: aide-securite
nav_order: 2
parent: "Help and reference"
---
# Security and limitations

- **Read-only:** software block/mount protections do not replace a hardware write blocker.
- **Cloning:** choosing the wrong destination can overwrite it completely; verify drives.
- **USB/HID:** post-connection checks cannot guarantee intercepting the earliest malicious actions.
- **Phones:** MTP/PTP and block storage use different protection workflows.
- **Antivirus:** stale signatures, encryption and missing analyzers reduce coverage.
- **Integrity:** SHA-256 compares content; it does not independently establish authenticity or provenance.
- **Reports:** preserve detailed outputs and logs alongside PDFs.

Test in VMs using disposable media first. Follow evidence handling policy and authorization.
