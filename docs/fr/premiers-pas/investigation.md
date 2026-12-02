---
layout: reference
title: "Première investigation"
permalink: /fr/premiers-pas/investigation/
translation_key: premiers-pas-investigation
nav_order: 3
parent: "Premiers pas"
---
# Première investigation

1. Choisir l'opérateur puis créer et activer une affaire dans **Investigation → Affaire en cours**.
2. Identifier un support de test et le monter en lecture seule.
3. Explorer les métadonnées et ajouter une preuve.
4. Vérifier la copie locale et l'empreinte **SHA-256**.
5. Lancer une analyse disponible ; noter alertes, erreurs et fichiers ignorés.
6. Lire le rapport, exporter l'affaire, vérifier l'archive puis démonter le support.

## Équivalent CLI pour démarrer

```bash
vigil cases create "Affaire de test" --operator "Analyste"
vigil cases list
vigil evidence add ID_AFFAIRE /chemin/fichier-test --operator "Analyste"
vigil evidence list ID_AFFAIRE
vigil cases export --help
```

Remplacer `ID_AFFAIRE` par l'identifiant réellement retourné. Toujours garder source et destination distinctes. Voir [Affaires et preuves]({{ '/fr/fonctions/affaires/' | relative_url }}).
