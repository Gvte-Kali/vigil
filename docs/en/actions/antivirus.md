---
layout: english
title: ClamAV antivirus
parent: Actions & analyses
grand_parent: English
nav_order: 11
translation_of: actions/antivirus.md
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

The full `scripts/clamav/vigil_clamav_full_scan.sh` sequence mounts, scans and unmounts. Check [signature updates](../clamav.md) before scanning.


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

Trusted YARA rules live in `config/yara/vigil_triage.yar`. Deep scans may
consult a reviewed, offline `config/antivirus/sha256-denylist.txt`.
Vigil does not upload hashes or files to an external reputation service.
Macros, unsigned executables and high entropy are indicators, not proof of
maliciousness.

The consolidated antivirus PDF records the profile, engine availability,
findings, coverage and one of five verdicts: **No threats detected**,
**Suspicious findings**, **Threats detected**, **Incomplete analysis** or
**Device blocked**. Coverage and verdict are separate concepts.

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
