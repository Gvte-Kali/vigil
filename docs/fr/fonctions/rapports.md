---
layout: reference
title: "Rapports et exports"
permalink: /fr/fonctions/rapports/
translation_key: fonctions-rapports
nav_order: 5
parent: "Fonctions"
---
# Rapports et exports

## À quoi ça sert ?

Présenter le périmètre des opérations, leurs résultats, les moteurs, avertissements et limites de couverture, puis conserver une trace.

## Comment l'utiliser ?

Lire le rapport Vigil consolidé depuis l'affaire ou la session. En installation complète, les PDF sont généralement sous `/opt/vigil/rapports`.

```bash
vigil cases export --help
vigil cases verify-archive --help
```

Exporter l'affaire vers une destination distincte et vérifier l'archive avant tout transfert.

## Résultat et précautions

Conserver le PDF **avec** JSON, TSV, journaux et autres sorties, lorsqu'ils existent. Un PDF seul ne certifie ni l'origine ni l'intégrité de la preuve. [Lire un rapport]({{ '/fr/premiers-pas/rapports/' | relative_url }}).
