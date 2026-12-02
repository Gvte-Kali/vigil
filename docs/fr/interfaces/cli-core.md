---
layout: reference
title: "Commandes CLI et Vigil Core"
permalink: /fr/interfaces/cli-core/
translation_key: interfaces-cli-core
nav_order: 3
parent: "Interfaces et commandes"
---
# CLI et Vigil Core

Vigil Core fournit les services partagés ; la CLI Typer expose des commandes utilisables en scripts. Les réponses techniques utilisent souvent JSON.

```bash
vigil --help
vigil --version
vigil doctor
vigil modules list
vigil devices list
vigil devices status
vigil antivirus status
vigil antivirus yara list
vigil cases list
```

Pour agir sur les supports ou les preuves, lire l'aide ciblée :

```bash
vigil devices --help
vigil antivirus --help
vigil cases --help
vigil evidence --help
```

`vigil` seul affiche l'aide, `vigil tui` ouvre les menus terminaux. Ne lancer les commandes d'écriture qu'après contrôle de la source, de la destination et des permissions.

L’aide CLI est en anglais par défaut. `-h` et `--help` fonctionnent à chaque niveau. `vigil tree` affiche l’arborescence complète. Le logo reste visible dans les aides interactives, sans effacer le terminal.

```bash
vigil tree
vigil antivirus -h
vigil antivirus yara -h
vigil antivirus yara import -h
```

Les commandes à résultat structuré affichent des tableaux en terminal interactif et conservent automatiquement le JSON lorsque stdout est redirigé. Les options globales se placent avant la commande. `--format table` force le rendu humain ; `--json` ou `--format json` conserve les données intégrales. Le scan et la mise à jour ClamAV conservent leurs sorties natives.

```bash
vigil modules list
vigil --json modules list
vigil --format table devices status
vigil cases list | jq .
```

### Intégrité et progression
Le montage rapide diffère l’empreinte exhaustive des fichiers, sans désactiver les protections RO. Le mode complet lit tous les fichiers réguliers accessibles et vérifie la référence au démontage lorsqu’elle est disponible. Ce n’est pas un hash brut du disque. Une référence créée ultérieurement ne prouve pas l’état antérieur du support. Les scans consolidés affichent une activité périodique même sans résultat ClamAV ; l’ETA peut être inconnue.

```bash
vigil devices mount --integrity fast
vigil devices mount --integrity full
vigil devices integrity status --target /investigation/sdb1
vigil devices integrity record --target /investigation/sdb1
vigil devices integrity verify --target /investigation/sdb1
```
