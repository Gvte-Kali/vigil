---
layout: reference
title: "Mise à jour et désinstallation"
permalink: /fr/installation/maintenance/
translation_key: installation-maintenance
nav_order: 2
parent: "Installation"
---
# Mettre à jour et désinstaller

Avant toute maintenance, terminer les analyses, démonter les supports et sauvegarder affaires et rapports.

## Mettre à jour l'installation système

```bash
cd /opt/vigil
git pull --ff-only
bash scripts/post-install/update-cli.sh
hash -r
vigil doctor
```

En installation utilisateur : `git pull --ff-only`, puis `.venv/bin/python -m pip install -e '.[desktop]'`.

## Désinstaller Debian/Parrot

```bash
cd /opt/vigil
bash scripts/post-install/uninstall.sh --dry-run
bash scripts/post-install/uninstall.sh --keep-data
```

**--keep-data** sauvegarde le site dans une archive. **--purge** peut détruire les données après confirmation : ne l'utiliser qu'avec des sauvegardes vérifiées. La suppression des dépendances est facultative et doit être testée en VM. Ne jamais retirer des règles sudoers au hasard ; vérifier avec `sudo visudo -c`.

Voir [FAQ]({{ '/fr/aide/faq/' | relative_url }}).
