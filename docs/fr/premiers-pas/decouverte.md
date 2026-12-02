---
layout: reference
title: "Découvrir Vigil"
permalink: /fr/premiers-pas/decouverte/
translation_key: premiers-pas-decouverte
nav_order: 1
parent: "Premiers pas"
---
# Découvrir Vigil en cinq minutes

1. Installer Vigil selon [le guide]({{ '/fr/installation/' | relative_url }}).
2. Exécuter `vigil doctor` et noter les dépendances manquantes.
3. Lancer `vigil gui` ou `vigil tui` dans un terminal interactif.
4. Repérer le **Tableau de bord**, **Investigation / Affaire en cours**, **Actions rapides** et **Système / Configuration**.
5. Choisir la langue et l'opérateur selon l'interface.

```bash
vigil --version
vigil doctor
vigil modules list
```

Les commandes CLI peuvent retourner du JSON. GUI, TUI et CLI réutilisent Vigil Core, mais toutes les actions ne disposent pas encore du même niveau de validation. Ensuite, [analysez une clé]({{ '/fr/premiers-pas/antivirus/' | relative_url }}).
