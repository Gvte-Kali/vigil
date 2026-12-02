---
layout: reference
title: "USB drives and protection"
permalink: /en/features/usb/
translation_key: fonctions-usb
nav_order: 1
parent: "Features"
---
# USB drives and protection

## What does it do?

Triage identifies drives and partitions before operations. **/investigation** holds read-only sources, while **/stockage** receives writable destinations.

## How to use it

In the GUI/TUI, select an operation, verify device capacity, port and partitions, then check mounting and unmounting results.

```bash
vigil devices list
vigil devices status
vigil devices verify
```

The `vigil devices triage`, `mount` and `unmount` commands require deliberate preparation: inspect `--help` first.

## Expected result and precautions

Stable device identity and verified protections. Do not rely solely on `/dev/sdX`, which can change. HID triage might not intercept the first actions of a malicious device. MTP/PTP do not use the same path as block drives. Software read-only controls cannot replace hardware protection.


## Case mount fingerprints

Case mounting offers **Fast** (default), which avoids reading all content, or **Full SHA-256**. Automatic census keeps metadata without content-based deduplication. Full mode displays estimated progress, processed bytes and file counts in the terminal. Unmounting recalculates the entire fingerprint only when a full reference was recorded. In fast mode, the audit explicitly states that no whole-volume verification was performed. For evidence preservation, retain hashes of preserved copies and acquisitions according to forensic policy.
