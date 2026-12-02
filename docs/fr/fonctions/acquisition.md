---
layout: reference
title: "Acquisition et analyse"
permalink: /fr/fonctions/acquisition/
translation_key: fonctions-acquisition
nav_order: 4
parent: "Fonctions"
---
# Acquisition et analyse

## À quoi ça sert ?

Copier un support à des fins d'investigation, examiner une image existante ou réaliser des analyses de fichiers sans modifier la source.

## Comment l'utiliser ?

Dans **Actions rapides**, choisir l'acquisition RAW ou l'opération autorisée, vérifier soigneusement source et destination distincte. Dans l'affaire, choisir les analyses disponibles.

```bash
vigil evidence inspect-raw /chemin/image.raw
vigil modules list
```

`inspect-raw` lit les métadonnées d'une image ; elle ne la monte pas.

## Résultat et précautions

Comparer les empreintes des données effectivement copiées et garder les journaux. **Le clonage peut écraser totalement la destination.** N'utiliser que des supports jetables pour les tests. Les modules disponibles sont listés dans `vigil modules list`.
