---
layout: reference
title: Premiers pas
permalink: /fr/premiers-pas/
translation_key: premiers-pas
nav_order: 3
---
# Premiers pas avec Vigil

1. Installez Vigil selon le [guide d'installation]({{ '/fr/installation/' | relative_url }}).
2. Exécutez `vigil doctor` et ouvrez `vigil gui` ou `vigil tui`.
3. Dans **Actions rapides**, sélectionnez **Antivirus** et identifiez un support USB de test autorisé.
4. Vérifiez le montage en lecture seule sous `/investigation`, puis choisissez **Standard** (ClamAV, YARA ciblé, analyses Office/PDF) ou **Approfondi** (YARA élargi, entropie et vérifications additionnelles).
5. Examinez le verdict, la couverture et le rapport PDF ; démontez le support avec Vigil avant de le retirer.
6. Si vous avez besoin de conserver des preuves, créez une affaire dans **Investigation → Affaire en cours**, vérifiez les SHA-256 et exportez l'affaire.

Un scan antivirus autonome **ne nécessite pas de créer une affaire**. `/stockage` reste distinct de la source examinée. Les protections logicielles de lecture seule ne remplacent pas un bloqueur matériel.
