---
layout: reference
title: "ClamAV antivirus"
permalink: /en/actions/antivirus/
translation_key: actions-antivirus
parent: Actions & analyses
nav_order: 11
redirect_from:
  - /en/actions/antivirus.html
---

# ClamAV antivirus

The script `scripts/clamav/vigil_clamav_scan.sh` scans directories mounted under `/investigation`. It can operate without a case and therefore does not add an event to a case's chain of custody. For a complete standalone workflow, use [Threat hunting](menaces.md).

## Run the scan

```bash
bash /opt/vigil/scripts/clamav/vigil_clamav_scan.sh
```

Select the mounted directories, then review the consolidated report. Progress is an estimate, particularly with archives.

## Options

| Option | Behavior |
|---|---|
| `--pdf` / `--no-pdf` | Generate a PDF (default) or disable it |
| `--log` / `--no-log` | Save the scanner log (disabled by default) |
| `--all --yes` | Scan every mounted directory without confirmation |
| `--user NAME` | Set the operator |
| `--comment TEXT` | Add a comment in noninteractive mode |
| `--archives` / `--no-archives` | Scan archive contents (default on) |
| `--size-unlimited` / `--size-limit` | Configure the practical 2047 MiB ceiling or a lower 512 MiB limit |
| `--alert-encrypted` / `--no-alert-encrypted` | Report encrypted archives (default on) |

## Interpret results

“Unlimited” is not literally unlimited: ClamAV can skip oversized or encrypted content. `Heuristics.Encrypted.*` flags uninspected encrypted content, not a confirmed infection. No alert does not guarantee safety.

The full `scripts/clamav/vigil_clamav_full_scan.sh` sequence mounts, scans and unmounts. Check [signature updates](../configuration/clamav.md) before scanning.


## Standard and Deep profiles

The GUI and TUI **Antivirus scan** action now prompts for one of two profiles.
The full-scan shell script also accepts `--profile standard` (default) or
`--profile deep`. Supplemental checks run **before unmounting** without
executing media files or requiring root.

| Check | Standard | Deep |
|---|:---:|:---:|
| ClamAV and HID triage | ✓ | ✓ |
| Targeted YARA with precompiled trusted local rules | ✓ | ✓ |
| Suspicious scripts and autorun | ✓ | ✓ |
| Office VBA analysis (oletools) | ✓ | ✓ |
| PDFiD when installed, plus basic PDF heuristics | ✓ | ✓ |
| Windows shortcuts (LnkParse3) | ✓ | ✓ |
| Encrypted ZIPs, hidden files, executables | ✓ | ✓ |
| Vigil shared forensic magic signatures | ✓ | ✓ |
| Wider YARA scan of eligible files | — | ✓ |
| Targeted entropy analysis | — | ✓ |
| Local SHA-256 reputation | — | ✓ |
| Authenticode verification (osslsigncode if installed) | — | ✓ |

The optional packages `yara-python`, `oletools` and `LnkParse3` are
installed separately from the required Vigil runtime. Missing engines,
unreadable files and budget limits must be reflected as **incomplete coverage**.
Static PDF indicators are heuristic; PDFiD is used only if available.

Bundled YARA rules are listed in `config/yara/manifest.json` with their
provenance, scan profile and hash. Deep includes Standard. Both profiles
load the rules offline.

In the GUI and TUI, open **Configuration → YARA catalog** to browse
bundled and custom rules by name, origin or profile. Import local `.yar`
or `.yara` files and select the profile. Standard rules go into
`yara/custom.yar` in the state directory. Deep-only rules go into
`yara/custom-deep.yar`. From the CLI, use `vigil antivirus yara list`,
`vigil antivirus yara import file.yar --profile deep` and
`vigil antivirus yara purge-legacy`. The purge targets previously
downloaded collections. See the [signature audit](../yara-signature-audit.md).

Deep can use an explicitly configured local SHA-256 list at
`config/antivirus/sha256-denylist.txt`. Vigil makes no online reputation
requests. Macros, active PDF content, unsigned binaries and high entropy are
indicators and require corroboration.

The consolidated antivirus PDF records the profile, engine availability,
findings, coverage and one of five verdicts: **No threats detected**,
**Suspicious findings**, **Threats detected**, **Incomplete analysis** or
**Device blocked**. Coverage and verdict are separate concepts. ClamAV test signatures and potentially unsafe tool detections produce the **Threats detected** verdict and retain their individual categories in the report. An encryption alert alone indicates a coverage limitation.

### Import local third-party rules

Obtain the files from the publisher, retain the licence and notices, and
review every file before import. An individual YARA file can contain rules
outside the intended selection. Vigil validates compilation of the whole
file and imports it offline. The audit suggests Deep for selected Elastic
Protections candidates.

Use **Configuration → YARA catalog → Import rules** in the GUI or TUI,
or run:

```bash
vigil antivirus yara import /path/to/rule.yar --profile deep
```

### Safe local fixture

```bash
cd /opt/vigil
mkdir -p /tmp/vigil-av-fixture
printf '%s\n' 'powershell -EncodedCommand ZgA=' > /tmp/vigil-av-fixture/start.ps1
/opt/vigil/.venv/bin/python vigil/av_enrichment.py --profile standard \\
  --root /tmp/vigil-av-fixture --output /tmp/vigil-av-standard.json
cat /tmp/vigil-av-standard.json
```

The example should find a script indicator. Exit status `2` means
incomplete coverage and does not necessarily mean a crash. This fixture is
not a security certification. The optional clamd daemon is not enabled as
an alternative to the existing ClamAV scanner without signature-store checks.


## Validate verdicts and USB triage

On a test workstation updated to `main`, close active operations and
check that `/investigation` is unmounted. Use two expendable devices
with harmless files, including one with partitions. Run the consolidated
scan from **Quick actions** in both the GUI and TUI.

1. Disconnect the test devices before the baseline, then connect both at the prompt. Confirm that previously connected devices are absent. Compare ports, partitions and capacities.
2. Select two comma-separated entries. Repeat with `all` and then `q`. Selecting a whole disk together with its partitions processes it only once.
3. Disconnect a device after triage and before selection. Confirm an explicit failure or refusal and that the other selections proceed. Inspect mount options during analysis for RO, `nosuid`, `nodev` and `noexec`.
4. Connect a phone in file transfer mode with a USB drive. Triage lists the phone with unverified access. The consolidated workflow mounts USB block storage only. The previous generic MTP mount could not establish the identity of the selected device. PTP, ADB and iOS are outside this workflow.
5. Scan clean files, then repeat with a document that exceeds the Standard YARA limit. Compare the console, PDF and `antivirus-report.json`. ClamAV can finish successfully even with limited overall coverage.
6. On an expendable corpus, verify the distinction between a test signature, an encrypted archive, a potentially dangerous tool and a threat. Check the ClamAV exit codes, YARA diagnostics and per-port mount results.
7. Check unmounting, logs and protection restoration after exiting Vigil. Test experimental HID devices only in an isolated VM. Post-connection inventory checks cannot guarantee interception of the first keystrokes.

Consolidated JSON v2 records verdict, engine execution and coverage separately.
Older indexes remain readable. The overall status can be partial even when
ClamAV completes. The `vigil antivirus scan` command still scans a path directly
and retains ClamAV exit codes. Acquisition uses its own source and destination
selection and shares USB inventory. Multiple selection applies to mounting
investigation volumes only.
