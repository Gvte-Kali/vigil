---
layout: reference
title: "Discover Vigil"
permalink: /en/getting-started/discovery/
translation_key: premiers-pas-decouverte
nav_order: 1
parent: "Getting started"
---
# Discover Vigil in five minutes

1. Install Vigil using [the guide]({{ '/en/installation/' | relative_url }}).
2. Run `vigil doctor` and note missing dependencies.
3. Launch `vigil gui` or `vigil tui` in an interactive terminal.
4. Find **Dashboard**, **Investigation / Current case**, **Quick actions** and **System / Configuration**.
5. Choose language and operator as provided by the interface.

```bash
vigil --version
vigil doctor
vigil modules list
```

CLI commands can return JSON. GUI, TUI and CLI share Vigil Core, but not every operation has reached the same validation level. Next [scan a test drive]({{ '/en/getting-started/antivirus/' | relative_url }}).
