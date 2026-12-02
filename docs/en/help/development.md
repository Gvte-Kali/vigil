---
layout: reference
title: "Technical and developer reference"
permalink: /en/help/development/
translation_key: aide-developpement
nav_order: 3
parent: "Help and reference"
---
# Technical and developer reference

For contributors only: this page **does not guarantee** that every planned capability is available.

| Path | Role |
|---|---|
| `vigil/cli.py` | CLI commands and TUI entrypoint |
| `vigil/session.py` | Supervision and launch |
| `vigil/core.py` | Discovery and diagnostics |
| `vigil/device_manager.py` | Devices and mounting |
| `vigil/storage.py` | Cases and evidence |
| `vigil/av_enrichment.py` | Supplemental antivirus checks |
| `scripts/post-install/` | Installation and maintenance |
| `scripts/pdf/` | Reports |

For unprivileged development:

```bash
git clone --branch main https://github.com/Gvte-Kali/vigil.git
cd vigil
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[desktop,security]'
.venv/bin/vigil doctor
```

The reference is the **current main code** and its tests. Migration audits and retired interface guides have been removed from the user documentation. See [GitHub](https://github.com/Gvte-Kali/vigil).
