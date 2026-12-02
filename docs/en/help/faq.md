---
layout: reference
title: "FAQ and troubleshooting"
permalink: /en/help/faq/
translation_key: aide-faq
nav_order: 1
parent: "Help and reference"
---
# FAQ and troubleshooting

## Is the TUI usable?

Yes: interactive workflows tested on Parrot OS work. Complete forensic validation and GUI/TUI parity remain in progress.

## Vigil does not detect a USB device

Check `vigil devices list`, `lsblk` and triage. Do not disable protections to force mounting.

## Why “Incomplete analysis”?

Check `vigil antivirus status`, signatures, optional analyzers, skipped files, encrypted archives and size limits. A negative scan is not a guarantee.

## A mount remains active after closing

Do not disconnect the drive. Inspect `vigil devices status`, logs and session restoration, then unmount safely.

## Fedora, Arch, Omarchy?

Interfaces can be tested in user mode; privileged operations are chiefly documented for Debian/Parrot.

## Where are the reports?

For site installs, generally `/opt/vigil/rapports`. Case data lives in state storage; user mode can use XDG paths.
