---
layout: reference
title: "Supports USB et protections"
permalink: /fr/fonctions/usb/
translation_key: fonctions-usb
nav_order: 1
parent: "Fonctions"
---
# Supports USB et protections

## À quoi ça sert ?

Le triage identifie les périphériques et partitions avant toute opération. **/investigation** accueille les sources examinées en lecture seule et **/stockage** les destinations modifiables.

## Comment l'utiliser ?

Depuis GUI/TUI, choisir l'opération, vérifier la capacité, le port et les partitions du support, puis contrôler le montage et sa restitution.

```bash
vigil devices list
vigil devices status
vigil devices verify
```

Les commandes `vigil devices triage`, `mount` et `unmount` sont réservées à des opérations préparées : consulter leur `--help`.

## Résultat attendu et précautions

Identité stable et protections effectivement vérifiées. Ne pas se fier seulement au nom `/dev/sdX` qui peut changer. Le triage HID n'intercepte pas nécessairement les premières actions d'un périphérique malveillant. MTP/PTP ne suit pas le même chemin que les disques bloc. La lecture seule logicielle ne remplace pas un bloqueur matériel.
