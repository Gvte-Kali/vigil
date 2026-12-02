---
layout: reference
title: "Installation"
permalink: /en/installation/
translation_key: installation
nav_order: 2
---
# Install Vigil

## Requirements

Linux, Python **3.11+**, Git, network access for cloning and enough space for images and reports. Full installation requires `sudo` and should first be tested in a VM using disposable media. See [compatibility]({{ '/en/installation/requirements/' | relative_url }}).

## Full Debian/Parrot site installation

```bash
sudo apt-get update
sudo apt-get install -- git python3
sudo mkdir -- /opt/vigil
sudo chown -- "$(id -u):$(id -g)" /opt/vigil
git clone --branch main --single-branch https://github.com/Gvte-Kali/vigil.git /opt/vigil
cd /opt/vigil
install -d -m 0700 logs rapports
bash scripts/post-install/post_install_vigil.sh --dry-run
bash scripts/post-install/post_install_vigil.sh --skip-apt-update
hash -r
vigil doctor
vigil gui
```

The post-install configures tools, mount locations, rules and launchers. Review **--dry-run** before changing the system.

## Unprivileged interface exploration

```bash
git clone --branch main https://github.com/Gvte-Kali/vigil.git
cd vigil
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[desktop]'
.venv/bin/vigil doctor
.venv/bin/vigil-gui
```

This **does not configure** privileged forensic protections or system mounts. To use the TUI, run `.venv/bin/vigil-tui` in an interactive terminal.

## Verify

```bash
vigil --help
vigil doctor
vigil tui
```

For user installations, prefix commands with `.venv/bin/`. Continue with [Getting started]({{ '/en/getting-started/' | relative_url }}) or [update and uninstall]({{ '/en/installation/maintenance/' | relative_url }}).
