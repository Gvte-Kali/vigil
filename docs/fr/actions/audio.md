---
layout: reference
title: "Audio"
permalink: /fr/actions/audio/
translation_key: actions-audio
parent: Analyse
nav_order: 268
redirect_from:
  - /actions/audio.html
  - /actions/audio/
---

# Audio

Repérer les fichiers audio et relever leur durée et leur débit avec `ffprobe`.

## Utilisation

Dans la page **Analyser un périphérique**, sélectionner l’utilisateur et le projet,
monter le support, puis lancer cette analyse.

Script : `scripts/analyse/vigil_audio.sh`.

## Options

| Option | Effet |
|---|---|
| `--pdf` / `--no-pdf` | Activer le rapport PDF (défaut) ou le désactiver |
| `--copy-to DIR` | Copier les fichiers retenus vers un dossier de travail |


## Résultat

Le rapport présente les statistiques puis les fichiers retenus avec leur chemin et
leur empreinte SHA-256. Les PDF sont écrits dans `/opt/vigil/rapports/`.

La durée et le débit facilitent le tri ; ils ne suffisent pas à établir l’origine d’un enregistrement.

Voir [le parcours d’analyse](analyse.md) et [les rapports PDF](../rapports-pdf/README.md).
