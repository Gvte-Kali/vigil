---
layout: reference
title: "Configuration"
permalink: /en/features/configuration/
translation_key: fonctions-configuration
nav_order: 6
parent: "Features"
---
# Configuration

## What does it do?

Set organization identity, operators, preferences and available scanning engines and rules.

## How to use it

In **System → Configuration**, inspect organization details and the module and YARA catalogs.

```bash
vigil doctor
vigil antivirus status
vigil antivirus yara list
vigil antivirus update --help
```

Signature updates and rule selection depend on installed tools.

## Results and precautions

Operator labels provide audit information, **not** access control. Review third-party rules and comply with their licenses.
