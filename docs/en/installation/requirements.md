---
layout: reference
title: "Requirements and compatibility"
permalink: /en/installation/requirements/
translation_key: installation-prerequis
nav_order: 1
parent: "Installation"
---
# Requirements and compatibility

| Component | Requirement |
|---|---|
| System | Linux; privileged operations chiefly tested on Debian and Parrot |
| Python | Version 3.11 or later |
| GUI | Graphical session and PySide6/Qt |
| TUI | Textual-compatible interactive terminal |
| Antivirus | ClamAV and signatures; optional YARA and additional analyzers |
| Permissions | Administrator for site configuration and authorized test devices |
| Storage | Space for images, evidence copies, logs and exports |

**Debian/Parrot** are the reference family. **Fedora, Arch/Omarchy and openSUSE** are portability targets without complete validation of system operations. The TUI has been tested on Parrot OS but not every forensic workflow.

```bash
python3 --version
vigil doctor
vigil antivirus status
```

Having a tool installed does not certify device protection: verify device identity and mounts. See [Security]({{ '/en/help/security/' | relative_url }}).
