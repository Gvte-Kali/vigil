---
layout: reference
title: "Installation"
permalink: /fr/installation/
translation_key: installation
nav_order: 2
---
# Installer Vigil

## Prérequis

Linux, Python **3.11+**, Git, réseau pour le clonage, espace pour images et rapports. L'installation complète nécessite un compte `sudo` et doit être testée d'abord en VM avec supports jetables. Consulter [la compatibilité]({{ '/fr/installation/prerequis/' | relative_url }}).

## Installation complète Debian/Parrot

```bash
sudo apt-get update
sudo apt-get install -- git python3
sudo mkdir -- /opt/vigil
sudo chown -- "$(id -u):$(id -g)" /opt/vigil
git clone --branch main --single-branch https://github.com/Gvte-Kali/vigil.git /opt/vigil
cd /opt/vigil
install -d -m 0700 logs rapports
bash scripts/post-install/post_install_vigil.sh --dry-run
bash scripts/post-install/post_install_vigil.sh --skip-apt-update
hash -r
vigil doctor
vigil gui
```

Le post-install prépare les outils, zones de montage, règles et lanceurs. Vérifier le résultat de **--dry-run** avant de modifier le système.

## Découverte sans privilèges

```bash
git clone --branch main https://github.com/Gvte-Kali/vigil.git
cd vigil
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[desktop]'
.venv/bin/vigil doctor
.venv/bin/vigil-gui
```

Cette installation **ne configure pas** les protections système ni les montages forensiques. Pour la TUI : `.venv/bin/vigil-tui` dans un terminal interactif.

## Vérification

```bash
vigil --help
vigil doctor
vigil tui
```

Pour l'installation utilisateur, préfixer les commandes par `.venv/bin/`. Continuer avec [Premiers pas]({{ '/fr/premiers-pas/' | relative_url }}) ou [mettre à jour/désinstaller]({{ '/fr/installation/maintenance/' | relative_url }}).
