---
layout: reference
title: "Configuration"
permalink: /fr/fonctions/configuration/
translation_key: fonctions-configuration
nav_order: 6
parent: "Fonctions"
---
# Configuration

## À quoi ça sert ?

Renseigner l'entité, les opérateurs, préférences et la disponibilité des moteurs et règles.

## Comment l'utiliser ?

Dans **Système → Configuration**, consulter l'entité, le catalogue de modules et de règles YARA.

```bash
vigil doctor
vigil antivirus status
vigil antivirus yara list
vigil antivirus update --help
```

La mise à jour des signatures et la sélection des règles dépendent des outils installés.

## Résultat et précautions

L'identité opérateur assure la traçabilité, **pas** un contrôle d'accès. Les règles tierces doivent être revues et utilisées conformément à leurs licences.
