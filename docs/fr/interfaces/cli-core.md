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

### Recette matérielle sous Parrot

Utiliser des supports de test jetables. Relever le périphérique et le point
de montage exacts dans les résultats Vigil. Dans cet exemple, les variables
désignent un disque jetable et le point retourné par le montage.

```bash
vigil devices list
SOURCE=/dev/sdb
vigil devices mount --device "$SOURCE" --zone investigation --integrity fast
vigil --json devices verify
TARGET=/investigation/sdb1
vigil --json devices integrity status --target "$TARGET"
vigil devices integrity record --target "$TARGET"
vigil devices integrity verify --target "$TARGET"
vigil --json devices integrity status --target "$TARGET"
vigil devices unmount --target "$TARGET"
vigil devices mount --device "$SOURCE" --zone investigation --integrity full
vigil --json devices integrity status --target "$TARGET"
```

- Adapter `SOURCE` et `TARGET` à chaque montage. Attendre RO vérifié,
  puis `deferred`, `recorded` et `verified` en mode rapide. En mode Full,
  attendre `recorded` à la fin du montage. Une lecture impossible ne doit
  produire aucune nouvelle référence exploitable.
- Refaire `devices integrity status --target …` dans le Shell et vérifier
  que la GUI et la TUI partagent la référence. Dans le Shell, utiliser Tab
  après `devices mount --integrity ` pour afficher `fast` et `full`.
- Tester un disque jetable à deux partitions, une archive chiffrée et un
  moteur momentanément silencieux. Lancer `vigil antivirus scan "$TARGET"`,
  puis `vigil antivirus case-scan ID_AFFAIRE --operator Analyste --profile deep`.
  Attendre un chronomètre actif et des limites explicites. Le scan d'affaire
  conserve les montages. Contrôler le verdict et les codes dans le PDF et les logs.
- Interrompre un scan volontairement lent avec Ctrl+C dans le Shell. Vérifier
  le retour au bandeau, l'absence de processus de scan et la protection RO
  avec `vigil --json devices verify`. Tester également le clonage, l'acquisition
  RAW et la synchronisation sur des destinations jetables.

La référence SHA-256 est parcourue en une seule passe. Sans inventaire fiable
du périmètre, le débit est observé et l'ETA reste inconnue. Les temps d'un
corpus synthétique en cache ne représentent pas les débits USB ou disque.

### Recette physique de la phase 1 sous Parrot OS

1. Sur une VM Parrot avec accès USB direct, utiliser une source de test et
   une destination sacrifiable, clairement identifiées par numéro de série.
   Démarrer Vigil, brancher la source et vérifier qu'elle reste démontée
   hors de Vigil. Monter en zone Investigation et confirmer RO avec
   `vigil --json devices verify` et `lsblk -o NAME,SERIAL,RO,MOUNTPOINTS`.
2. Depuis le terminal classique et le terminal intégré, lancer un scan
   ClamAV/YARA avec une archive chiffrée, une fixture de détection et
   quelques fichiers ignorés. Réduire le terminal à 40 colonnes et refaire
   avec `NO_COLOR=1`. Comparer les alertes, limites et concordances entre
   l'affichage, les journaux, les résultats JSON et le PDF. En analyse
   d'affaire, vérifier que le montage est conservé.
3. Avec la source démontée, lancer `vigil acquisition image` et
   `vigil acquisition clone` sur des supports jetables. Tester
   l'annulation, Ctrl+D et Ctrl+C à la sélection et à la confirmation,
   puis Ctrl+C pendant une copie sacrifiable. Comparer les modes et les
   montages avant/après, vérifier la restitution du verrou d'opération et
   l'absence de changement sur la source. Vérifier la SHA-256 et la
   traçabilité après une acquisition complète. L'imageur historique
   E01/AFF requiert une source déjà RO et une destination accessible en RW.
4. Fermer Vigil, confirmer la restitution des protections et des
   montages de session, puis recommencer après un arrêt brutal simulé.
   Ouvrir et imprimer une couverture A4 en niveaux de gris pour vérifier
   les logos, le verdict et les zones de commentaires et de signature.

Le journal brut ClamAV est conservé. Son format texte délimité par des
retours à la ligne ne permet pas de reconstituer de façon certaine un nom
de fichier qui contient lui-même un saut de ligne.

### Langue des rapports

Dans la GUI et la TUI, ouvrez **Configuration → Système → Rapports**.
Le réglage est commun à l’entité et concerne les prochains PDF. Les choix
sont Français, English ou Automatique. En mode automatique, le rapport suit
la langue de l’interface ou de la session. Une invocation directe du
générateur sans contexte de langue utilise le français.

```bash
vigil --json reports show
vigil reports set-language fr
vigil reports set-language auto
vigil antivirus case-scan ID_AFFAIRE --operator Analyste --report-language en
```

`vigil analysis run` accepte aussi `--report-language fr|en`. Cette option
est prioritaire pour l’opération et ne modifie pas le réglage de l’entité.
Les PDF portent leur code de langue et les nouveaux rapports antivirus
consolidés l’indiquent aussi dans leurs métadonnées JSON. Les journaux, les
données forensiques et les anciens rapports restent disponibles sous leur
forme originale.

### Aide et opérations en terminal

- `vigil` ouvre l’aide de la CLI. Utilisez `vigil shell` pour ouvrir le Shell interactif.
- Le recensement manuel d’une affaire et le démontage du stockage depuis
  les actions rapides affichent des étapes numérotées en terminal classique.
  Le journal de l’opération reste consultable au-dessus de l’avancement.
- En terminal très réduit, dans une sortie redirigée ou intégrée, le
  parcours conserve sa présentation de repli.
