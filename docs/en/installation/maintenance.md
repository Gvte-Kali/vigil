---
layout: reference
title: "Update and uninstall"
permalink: /en/installation/maintenance/
translation_key: installation-maintenance
nav_order: 2
parent: "Installation"
---
# Update and uninstall

Before maintenance, finish analysis, unmount devices and back up cases and reports.

## Update a site installation

```bash
cd /opt/vigil
git pull --ff-only
bash scripts/post-install/update-cli.sh
hash -r
vigil doctor
```

For user installs: `git pull --ff-only` then `.venv/bin/python -m pip install -e '.[desktop]'`.

## Uninstall on Debian/Parrot

```bash
cd /opt/vigil
bash scripts/post-install/uninstall.sh --dry-run
bash scripts/post-install/uninstall.sh --keep-data
```

**--keep-data** creates a backup archive. **--purge** can destroy data after confirmation: only use it with verified backups. Dependency removal is optional and should be tested in a VM. Never delete sudoers rules blindly; validate with `sudo visudo -c`.

See [FAQ]({{ '/en/help/faq/' | relative_url }}).
