---
layout: reference
title: "CLI commands and Vigil Core"
permalink: /en/interfaces/cli-core/
translation_key: interfaces-cli-core
nav_order: 3
parent: "Interfaces and commands"
---
# CLI and Vigil Core

Vigil Core provides shared services; the Typer CLI exposes scriptable commands. Technical responses are often JSON.

```bash
vigil --help
vigil --version
vigil doctor
vigil modules list
vigil devices list
vigil devices status
vigil antivirus status
vigil antivirus yara list
vigil cases list
```

For operations on drives or evidence, inspect subcommand help:

```bash
vigil devices --help
vigil antivirus --help
vigil cases --help
vigil evidence --help
```

Bare `vigil` displays help; `vigil tui` opens terminal menus. Never run write commands without confirming source, destination and permissions.
