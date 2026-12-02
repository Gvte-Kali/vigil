---
layout: reference
title: "Acquisition and analysis"
permalink: /en/features/acquisition/
translation_key: fonctions-acquisition
nav_order: 4
parent: "Features"
---
# Acquisition and analysis

## What does it do?

Copy media for investigation, inspect an existing disk image or analyze files without changing the source.

## How to use it

Under **Quick actions**, choose RAW acquisition or another authorized action, carefully verify distinct source and destination. In a case, select available analysis.

```bash
vigil evidence inspect-raw /path/image.raw
vigil modules list
```

`inspect-raw` reads image metadata and does not mount it.

## Results and precautions

Compare hashes over actually copied contents and retain logs. **Cloning can overwrite the entire destination.** Use disposable devices for tests. Available modules are listed by `vigil modules list`.
