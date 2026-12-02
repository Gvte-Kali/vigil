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


## Empreintes au montage d'une affaire

Le montage propose deux modes : **Rapide** (par défaut), sans lecture complète des contenus, ou **SHA-256 complet**. Le recensement automatique conserve les métadonnées et n'effectue pas le dédoublonnage par contenu. Le mode complet affiche dans le terminal le pourcentage estimé, les octets traités et les fichiers parcourus. Lors du démontage, Vigil ne recalcule une empreinte globale que si une référence complète a été enregistrée. En mode rapide, le journal indique explicitement que la vérification globale n'a pas été réalisée. Pour une preuve destinée à l'archivage, conserver les empreintes des copies et acquisitions selon la procédure forensique.
