---
layout: reference
title: "Référence technique et développement"
permalink: /fr/aide/developpement/
translation_key: aide-developpement
nav_order: 3
parent: "Aide et références"
---
# Référence technique et développement

Cette page s'adresse aux contributeurs ; elle **ne garantit pas** la disponibilité de toutes les fonctionnalités.

| Chemin | Rôle |
|---|---|
| `vigil/cli.py` | Commandes CLI et entrée TUI |
| `vigil/session.py` | Supervision et lancement |
| `vigil/core.py` | Découverte et diagnostic |
| `vigil/device_manager.py` | Périphériques et montage |
| `vigil/storage.py` | Affaires et preuves |
| `vigil/av_enrichment.py` | Contrôles antivirus complémentaires |
| `scripts/post-install/` | Installation et maintenance |
| `scripts/pdf/` | Rapports |

Pour développer sans privilèges :

```bash
git clone --branch main https://github.com/Gvte-Kali/vigil.git
cd vigil
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[desktop,security]'
.venv/bin/vigil doctor
```

La référence à utiliser est le **code actuel de main** et ses tests. Les audits de migration et pages d'interface abandonnées ont été retirés de la documentation utilisateur. Voir [GitHub](https://github.com/Gvte-Kali/vigil).
