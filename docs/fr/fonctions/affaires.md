---
layout: reference
title: "Affaires et preuves"
permalink: /fr/fonctions/affaires/
translation_key: fonctions-affaires
nav_order: 3
parent: "Fonctions"
---
# Affaires et preuves

## À quoi ça sert ?

Une affaire relie opérateur, éléments de preuve, analyses, empreintes et rapports. Le scan antivirus autonome ne nécessite pas d'affaire.

## Comment l'utiliser ?

Dans **Investigation → Affaire en cours**, créer et activer une affaire, puis ajouter les preuves et vérifier les copies.

```bash
vigil cases create "Affaire de test" --operator "Analyste"
vigil cases list
vigil evidence add ID_AFFAIRE /chemin/preuve --operator "Analyste"
vigil evidence list ID_AFFAIRE
vigil evidence verify --help
```

## Résultat et précautions

Une affaire et des traces d'intégrité vérifiables. Utiliser l'identifiant renvoyé par `cases create`. Ne pas fusionner plusieurs `cases.sqlite` sans validation. SHA-256 ne prouve pas l'authenticité d'une preuve.
