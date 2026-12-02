---
layout: reference
title: "FAQ et dépannage"
permalink: /fr/aide/faq/
translation_key: aide-faq
nav_order: 1
parent: "Aide et références"
---
# FAQ et dépannage

## La TUI est-elle utilisable ?

Oui : les parcours interactifs testés sous Parrot OS fonctionnent. La validation forensique complète et la parité GUI/TUI restent en cours.

## Vigil ne détecte pas un USB

Vérifier `vigil devices list`, `lsblk` et le triage. Ne pas désactiver les protections pour forcer le montage.

## Pourquoi « analyse incomplète » ?

Contrôler `vigil antivirus status`, les signatures, moteurs facultatifs, fichiers ignorés, archives chiffrées et limites de taille. Un scan négatif n'est pas une garantie.

## Un montage reste actif après fermeture

Ne pas retirer le support. Examiner `vigil devices status`, le journal et le bilan de restitution, puis démonter proprement.

## Fedora, Arch, Omarchy ?

Les interfaces peuvent être testées en mode utilisateur ; les opérations privilégiées sont principalement documentées pour Debian/Parrot.

## Où sont les rapports ?

En installation système, généralement `/opt/vigil/rapports`. Les données d'affaire sont dans l'espace d'état ; le mode utilisateur peut utiliser les chemins XDG.
