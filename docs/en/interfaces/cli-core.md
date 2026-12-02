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

CLI help defaults to English. Both `-h` and `--help` work at every level. `vigil tree` displays the complete command hierarchy. Interactive help retains the Vigil logo without clearing the terminal.

```bash
vigil tree
vigil antivirus -h
vigil antivirus yara -h
vigil antivirus yara import -h
```

Structured commands display human-readable tables in interactive terminals and preserve JSON when stdout is redirected. Global options precede the command. `--format table` forces human-readable output; `--json` or `--format json` retains the full payload. ClamAV scan and update retain native output.

```bash
vigil modules list
vigil --json modules list
vigil --format table devices status
vigil cases list | jq .
```

### Integrity and progress
Fast mounting defers the complete file-tree fingerprint without disabling RO protections. Full mode reads accessible regular files and verifies the baseline at unmount when available. It is not a raw disk hash. A later baseline cannot prove the earlier state of the device. Consolidated scans show periodic activity even without ClamAV results; ETA may be unknown.

```bash
vigil devices mount --integrity fast
vigil devices mount --integrity full
vigil devices integrity status --target /investigation/sdb1
vigil devices integrity record --target /investigation/sdb1
vigil devices integrity verify --target /investigation/sdb1
```

### Parrot hardware acceptance

Use expendable test media. Read the exact device and mount point from Vigil
output. In this example the variables identify an expendable disk and the
mount point returned by the mount operation.

```bash
vigil devices list
SOURCE=/dev/sdb
vigil devices mount --device "$SOURCE" --zone investigation --integrity fast
vigil --json devices verify
TARGET=/investigation/sdb1
vigil --json devices integrity status --target "$TARGET"
vigil devices integrity record --target "$TARGET"
vigil devices integrity verify --target "$TARGET"
vigil --json devices integrity status --target "$TARGET"
vigil devices unmount --target "$TARGET"
vigil devices mount --device "$SOURCE" --zone investigation --integrity full
vigil --json devices integrity status --target "$TARGET"
```

- Adapt `SOURCE` and `TARGET` for each mount. Expect verified RO, then
  `deferred`, `recorded` and `verified` in Fast mode. In Full mode expect
  `recorded` at the end of mounting. A read failure must leave no new
  usable reference.
- Run `devices integrity status --target …` in the Shell and check that
  GUI and TUI share the reference. Press Tab after
  `devices mount --integrity ` to complete `fast` or `full`.
- Test two partitions, an encrypted archive, and a temporarily quiet
  scanner. Run `vigil antivirus scan "$TARGET"`, then
  `vigil antivirus case-scan CASE_ID --operator Analyst --profile deep`.
  Expect a live timer and explicit coverage limitations. Case scanning
  leaves the mounts in place. Check the verdict and engine exits in the PDF and logs.
- Interrupt a deliberately slow scan with Ctrl+C in the Shell. Check
  that the banner returns, the scan process exits, and protection remains
  RO with `vigil --json devices verify`. Also test cloning, RAW acquisition
  and flushing on expendable destinations.

SHA-256 reads the tree in one pass. Without a trusted total, measured
throughput is shown and the ETA remains unknown. Cached synthetic workloads
do not represent USB or disk performance.
