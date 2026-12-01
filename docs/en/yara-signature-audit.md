---
layout: reference
title: "YARA signature audit"
permalink: /en/yara-signature-audit/
translation_key: yara-signature-audit
nav_exclude: true
---

# YARA signature audit for USB media

Local validation date: 1 December 2026. The active catalog is defined by
`config/yara/manifest.json`. Third-party files retain their original
notices. Excerpts of mixed files are identified in the manifest and in their
headers. Original licences are kept under `config/yara/licenses/`.

## ReversingLabs

The operator supplied the inventory, which was checked against Git revision
`e0a0be54aa1e11ccfd6854e4f19e9476f328fd84` of
[reversinglabs-yara-rules](https://github.com/reversinglabs/reversinglabs-yara-rules).
The MIT-licensed inventory counted 310 files and 1,240 declarations. The 292
bundled files follow that inventory's STANDARD and DEEP decisions. Each
imported file and compiled rule identifier was compared with the inventory,
and its SHA-256 was checked against the upstream blob. Patterns and
conditions are those of the cited revision.

| Category | Standard | Additional in Deep |
|---|---:|---:|
| Backdoors | 29 | 0 |
| Downloaders | 1 | 0 |
| Infostealers | 8 | 0 |
| Ransomware | 234 | 8 |
| Rootkits | 1 | 0 |
| Trojans | 5 | 3 |
| Viruses | 1 | 2 |
| **Total** | **279** | **13** |

The exact balance is **948 declarations outside the catalog**: 12 under
review, 4 requiring a fix, 1 PUA rule and 931 certificate rules. The 18
excluded files include the certificate rules file. Reasons include
permissive branches, format guards that do not cover every condition branch,
and limitations inherent to certificate-based detections.

## Other sources reviewed

Upstream counts include `.yar` and `.yara` files at the cited revision.
Beyond ReversingLabs, the review covered licensing, inventory and selected
candidates. It did not audit every upstream file individually.

| Repository | Revision | Upstream licence | Upstream files | Decision |
|---|---|---|---:|---|
| JPCERTCC/jpcert-yara | `7837438e7bcb100bcc7f9d2be09152b19d967c0c` | BSD-3-Clause | 86 | 32 new rules. MedusaLocker3 was already present. |
| mandiant/red_team_tool_countermeasures | `3561b71724dbfa3e2bb78106aaa2d7f8b892c43b` | BSD-2-Clause | 173 | No active rules. macOS GORAT was removed as a contextual indicator. |
| elastic/protections-artifacts | `418cfd9aaa89ffc4b6a55e3d01c384facf4fd548` | Elastic License 2.0 | 1,057 | 31 candidates compiled locally. Excluded from the official catalog. |
| Neo23x0/signature-base | `a09dc48ba4078e10d725169e860ef6a7fa598d79` | DRL 1.1 | 756 | Author attribution in alerts and reports is a prerequisite. |
| Yara-Rules/rules | `0f93570194a80d2f2032869055808b0ddcdfb360` | GNU GPL v2 at repository root | 566 | Four GPLv2 candidate files. No imports from this repository. |
| Volexity/threat-intel | `683296427d8c7f08938ce6c587f618c938cf4c54` | BSD-2-Clause | 27 | Eight rules selected. DISGOMOJI remained out of scope. |
| bartblaze/Yara-rules | `5cc871d82361de8a80d387ec8bbd01fe4258b4a9` | MIT | 110 | 19 rules added. LNKR excluded for low-threshold branches on common JavaScript strings. |
| advanced-threat-research/Yara-Rules | `1919562a59f190bda60c982424f6a24c542ee3e0` | Apache-2.0 | 125 | 23 rules added. VBS Mykins excluded for short alternatives and a low threshold. |

Vigil's own EICAR rule is included separately for validation.

## Advanced Threat Research

The supplied audit counted 167 rules and proposed 24 across both profiles.
The candidate upstream file hashes were checked against the cited revision.
The package includes the Apache-2.0 licence.

The catalog adds **18 Standard and five additional Deep rules**. The
Derusbi, SoftCell, Darkside and Netwalker files contain the selected
declarations and required headers and imports. The manifest also records
the upstream hash for each of those four excerpts.

`Lockbit2_Jul21` remains on hold. Its `all of them` branch can match without
a format guard or size limit. The catalog already includes a ReversingLabs
LockBit rule. The other unselected rules remain outside the catalog.

## Bart Blaze

The revision `5cc871d82361de8a80d387ec8bbd01fe4258b4a9` was confirmed
upstream. The supplied inventory counted 111 files and 144 rules, including
23 candidates. The candidate hashes were checked against upstream blobs.
The package includes the MIT licence.

The catalog adds **eight Standard and 11 additional Deep rules**. The
upstream extensionless GootLoader file ships with a `.yar` extension. The
IcedID file contains the selected rule. Eight Windows rules matched patterns
quoted in the audit report. They now require PE format and preserve their
upstream conditions. The manifest contains both hashes and records the
adaptations.

Jupyter and Pulsar remain on hold due to text matches. RoyalRoad RTF needs
a broader document corpus. The structural WinRAR ADS rule remains outside
the antivirus catalog. Both profiles returned zero matches when the audit
report was rescanned. The CryLock test checks the same markers in text and
in an inert synthetic PE fixture.

## Elastic Protections

The supplied audit counted 3,070 rules in 1,057 files. It proposed 44 Deep
candidates and no Standard candidates. The revision was confirmed in the
[Elastic Protections repository](https://github.com/elastic/protections-artifacts).
The SHA-256 hashes of the 31 files that contain the candidates match the audit.

Thirteen offensive or dual-use tool signatures were excluded. The other 31
declarations compiled individually and together with yara-python 4.5.4,
without includes or warnings. They produced zero matches on the 15 clean
test files and the audit report. Representative sample testing is required
to measure detection or false positive rates.

The [Elastic License 2.0](https://www.elastic.co/licensing/elastic-license)
permits redistribution under its terms, which restrict certain hosted or
managed services. Rights for bundling in Vigil's GPLv3-licensed official
catalog remain to be established under the project's licensing criteria.
The package contains no Elastic signatures. Authorized operators can use
the [local import workflow](actions/antivirus.md#import-local-third-party-rules).

## JPCERT/CC and Mandiant

The JPCERT/CC audit considers 36 of 239 declarations. Git revisions and
candidate file hashes were verified. The original BSD-3-Clause licence
accompanies the signatures. Mixed files were reduced to the selected
declarations with imports and notices. The manifest records upstream and
local hashes.

The catalog adds **19 Standard and 13 additional Deep rules**. Four Deep
candidates matched strings quoted in the audit and remain on hold:
`BlackTech_AresPYDoor_str`, `Kimsuky_downloader_vbs`, `malware_SysrvBot`
and `backdoor_SysrvBot_webshell`.

The Mandiant audit classified 24 of 172 unique rules as contextual. None
are active in the antivirus profiles. This decision removes the macOS
GORAT rule previously used in Deep. Neither profile found YARA matches in
either audit report after these changes.

## Volexity

At revision `683296427d8c7f08938ce6c587f618c938cf4c54`, the eight selected
rules carry the publisher's BSD-2-Clause licence, included in the package.
Four UTA0560 signatures are in Standard. Two Govershell and two Brickstorm
signatures are in Deep. The three excerpts retain imports, metadata and
upstream hashes. Exploit and reconnaissance rules, macros, web shells and
DeepData extensions remain outside this selection. Both profiles produced
zero matches in the Volexity and Signature Base audit reports.

## Signature Base

Revision `a09dc48ba4078e10d725169e860ef6a7fa598d79` matches the audit.
The 44 Standard and 50 Deep candidates refer to 51 files at that revision.
DRL 1.1 requires author attribution in every detection message as well as
redistribution notices. Vigil currently displays the rule identifier and
collection in those messages. The official catalog contains no Signature
Base rules. Integration requires individual licence validation and author
attribution in alerts and reports.

## YARA Community and ESET

The Yara-Rules/rules commit is `0f93570194a80d2f2032869055808b0ddcdfb360`
with tree `641f8f6e9d2723dc960b7bc751da371d13c66ad8`. The headers of the
four files containing the ten Stuxnet, AsyncRAT, Petya and WannaCry
candidates carry the repository's GPLv2 notice. Permission compatible
with redistribution in Vigil's GPLv3 catalog has yet to be established
and these files remain outside it.

Linux/Moose and Linux/Onimiki were identified during the earlier YARA
Community review. Deep now includes their original files directly from
ESET revision `8921a81d245cce3f9b7a199b123d221ed8f1fe33`. The files
retain their BSD-2-Clause notices, licence and manifest hashes. They add
three signatures and one private helper. Both profiles returned zero
matches on the YARA Community audit report.

## Measured validation

Python 3.12 and yara-python 4.5.4 were used for strict compilation without
includes. The 15 clean files included training text, administration scripts,
configuration, Autorun without a command, OOXML, PDF, ZIP, PNG, WAV, two
system ELF binaries and two Windows launchers distributed with pip. Both
profiles scanned this same small corpus directly using YARA, without the
other Vigil heuristics.

| Profile | Compiled rules including EICAR | Compilation | Cache | Scan of 15 files |
|---|---:|---:|---:|---:|
| Standard | 330 | 245.68 ms | 3,134,793 bytes | 13.12 ms |
| Deep | 380 | 222.10 ms | 3,353,948 bytes | 12.96 ms |

No matches, warnings or timeouts occurred. The measurement process peaked
at 64,872 KiB RSS after both profiles. The timings are from one run. Positive
tests use EICAR and a harmless custom rule marker to verify the detection
path. They do not measure detection on real malware.

No malicious samples were collected or executed. Coverage remains focused
on executables, particularly ransomware. Malicious documents, USB
propagation scripts, LNK, Android and exploit payloads require dedicated
signatures and broader validation. Static rules cover bytes the engine can
access. This sample does not provide a production false positive rate.
