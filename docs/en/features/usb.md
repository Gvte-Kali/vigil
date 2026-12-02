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
