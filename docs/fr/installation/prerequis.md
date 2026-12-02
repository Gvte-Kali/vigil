---
layout: reference
title: "Prérequis et compatibilité"
permalink: /fr/installation/prerequis/
translation_key: installation-prerequis
nav_order: 1
parent: "Installation"
---
# Prérequis et compatibilité

| Élément | Attendu |
|---|---|
| Système | Linux ; opérations privilégiées principalement testées sur Debian et Parrot |
| Python | Version 3.11 ou plus |
| GUI | Session graphique et PySide6/Qt |
| TUI | Terminal interactif compatible Textual |
| Antivirus | ClamAV et signatures ; YARA et analyseurs optionnels selon les contrôles |
| Autorisations | Compte administrateur pour la préparation système et supports de test autorisés |
| Disques | Espace pour acquisitions, copies de preuves, journaux et exports |

**Debian/Parrot** constituent la famille de référence. **Fedora, Arch/Omarchy, openSUSE** restent des cibles de portabilité, sans validation complète des opérations système. La TUI a été testée sous Parrot OS, mais pas tous les parcours forensiques.

```bash
python3 --version
vigil doctor
vigil antivirus status
```

Un outil installé ne certifie pas la protection d'un périphérique : vérifier ses montages et son identité. Lire [Sécurité]({{ '/fr/aide/securite/' | relative_url }}).
