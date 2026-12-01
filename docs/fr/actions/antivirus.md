---
layout: reference
title: "Antivirus"
permalink: /fr/actions/antivirus/
translation_key: actions-antivirus
parent: Analyse
nav_order: 265
grand_parent: Actions
redirect_from:
  - /actions/antivirus.html
  - /actions/antivirus/
---

# Antivirus ClamAV

`scripts/clamav/vigil_clamav_scan.sh` analyse les dossiers montés sous
`/investigation`, sans projet et sans journal de traçabilité de projet.
Depuis l’accueil, utiliser plutôt [Recherche de menaces](menaces.md) pour le parcours complet.

## Lancement

```bash
bash /opt/vigil/scripts/clamav/vigil_clamav_scan.sh
```

Choisir les dossiers à scanner, puis consulter le rapport consolidé.
La progression est une estimation, notamment pendant le traitement des archives.

## Options

| Option | Effet |
|---|---|
| `--pdf` / `--no-pdf` | Rapport consolidé activé par défaut |
| `--log` / `--no-log` | Conservation du journal désactivée par défaut |
| `--all --yes` | Tous les dossiers, sans confirmation |
| `--user NOM` | Choisir l’opérateur |
| `--comment TXT` | Ajouter un commentaire en mode non interactif |
| `--archives` / `--no-archives` | Analyse du contenu des archives activée par défaut |
| `--size-unlimited` / `--size-limit` | Plafond configuré à `2047M` par défaut, ou `512M` en mode limité |
| `--alert-encrypted` / `--no-alert-encrypted` | Signalement des archives chiffrées activé par défaut |

## Interpréter les résultats

Le mode nommé « illimité » reste soumis au plafond configuré et aux limites de
ClamAV : un fichier trop gros peut être ignoré. Examiner les avertissements et les erreurs.
Une alerte `Heuristics.Encrypted.*` signale un contenu chiffré non inspecté ; elle
ne suffit pas à conclure à une infection. Un résultat sans détection ne garantit
pas l’absence de menace.

## Variante complète en terminal

`scripts/clamav/vigil_clamav_full_scan.sh` enchaîne montage, scan et démontage.
Il accepte les options PDF, journal, utilisateur, archives, taille et chiffrement
ci-dessus. Sans `--user`, il choisit un utilisateur configuré selon le contexte
interactif ou actif. Cette variante n’a pas de bouton dédié dans l’accueil.

Mettre les [signatures à jour](../configuration/clamav.md) avant un scan.


## Deux profils : Standard et Approfondi

Le bouton **Scan antivirus** dans la GUI et la TUI propose exactement deux profils.
Le script de scan complet peut aussi être lancé avec `--profile standard` (par défaut)
ou `--profile deep` (approfondi). Les contrôles statiques sont exécutés **avant le
démontage**, sans lancer les fichiers du périphérique et sans exiger root.

| Contrôle | Standard | Approfondi |
|---|:---:|:---:|
| ClamAV et triage HID | ✓ | ✓ |
| YARA ciblé (règles locales compilées une fois) | ✓ | ✓ |
| Scripts et autorun suspects | ✓ | ✓ |
| Macro Office via oletools | ✓ | ✓ |
| PDFiD (si installé) et indicateurs PDF intégrés | ✓ | ✓ |
| Raccourcis LNK via LnkParse3 | ✓ | ✓ |
| Archives ZIP chiffrées, fichiers cachés, exécutables | ✓ | ✓ |
| Signatures magiques de l'audit de formats Vigil | ✓ | ✓ |
| YARA élargi à tous les fichiers éligibles | — | ✓ |
| Entropie ciblée | — | ✓ |
| Réputation SHA-256 locale | — | ✓ |
| Signature Authenticode avec osslsigncode (si installé) | — | ✓ |

Les dépendances Python de sécurité (`yara-python`, `oletools`, `LnkParse3`)
sont optionnelles : si elles ne sont pas disponibles, Vigil doit **signaler une
couverture incomplète**, sans annoncer que tout le support est sûr. Le support
reste monté en lecture seule. La détection PDF intégrée est heuristique ;
PDFiD est utilisé uniquement lorsqu'il est installé.

Les signatures YARA intégrées sont déclarées dans `config/yara/manifest.json`
avec leur provenance, leur profil et leur empreinte. Le profil approfondi
inclut le standard. Les scans chargent ces sources hors ligne.

Dans la GUI et la TUI, ouvrir **Configuration → Catalogue YARA** pour rechercher
les règles intégrées et personnalisées par nom, origine ou profil. Ce catalogue
fonctionne hors ligne. Il permet d’importer des fichiers `.yar` ou `.yara` et de
choisir le profil. Les règles standard vont dans `yara/custom.yar` sous le
répertoire d’état. Les règles réservées au profil approfondi vont dans
`yara/custom-deep.yar`. Depuis la CLI, utiliser `vigil antivirus yara list`,
`vigil antivirus yara import fichier.yar --profile deep` et
`vigil antivirus yara purge-legacy`. La purge cible les anciennes collections
téléchargées. Voir [l’audit des signatures](../yara-signature-audit.md).
Le mode approfondi peut utiliser une liste SHA-256 locale et explicitement
configurée dans `config/antivirus/sha256-denylist.txt`. Aucune interrogation
de réputation sur Internet n'est effectuée. Une macro, un PDF actif, une
signature absente ou une forte entropie représentent **des indicateurs**, et
non une preuve suffisante de malware.

Le rapport antivirus consolidé affiche le profil, la couverture, les moteurs,
les indicateurs et l'un des cinq verdicts : **aucune menace détectée**,
**éléments suspects**, **menaces détectées**, **analyse incomplète** ou
**périphérique bloqué**. Le verdict et la couverture sont deux informations
distinctes. Les détections ClamAV de signatures de test ou d’outils potentiellement dangereux entraînent le verdict **menaces détectées** tout en conservant leur catégorie dans le rapport. Une alerte de chiffrement seule indique une limite de couverture. Les limites de taille, de temps et de nombre de fichiers sont
mentionnées comme limitations.

### Import local de règles tierces

Pour utiliser des signatures externes sous leur propre licence, récupérer
les fichiers depuis leur fournisseur, conserver la licence et les notices,
puis importer les fichiers locaux sélectionnés. Dans le cas d’Elastic
Protections, l’audit recommande le profil **Approfondi**. Examiner chaque
fichier avant import. Un fichier YARA peut réunir plusieurs règles, dont
certaines hors de la sélection. Vigil valide la compilation du fichier
entier et l’importe hors ligne.

Depuis la GUI ou la TUI, ouvrir **Configuration → Catalogue YARA →
Importer des règles**. L’équivalent en CLI est :

```bash
vigil antivirus yara import /chemin/vers/regle.yar --profile deep
```

### Tester le moteur sans périphérique

```bash
cd /opt/vigil
mkdir -p /tmp/vigil-av-fixture
printf '%s\n' 'powershell -EncodedCommand ZgA=' > /tmp/vigil-av-fixture/start.ps1
/opt/vigil/.venv/bin/python vigil/av_enrichment.py --profile standard \\
  --root /tmp/vigil-av-fixture --output /tmp/vigil-av-standard.json
cat /tmp/vigil-av-standard.json
```

Le test doit trouver un indicateur sur `start.ps1`. Le code de sortie
`2` signifie une couverture partielle, pas nécessairement un plantage.
**Ne pas utiliser ce test pour certifier un périphérique sain.**

Le service ClamAV `clamd` reste facultatif et n'est pas activé comme
substitut au moteur historique sans vérification de la base de signatures.

## Recette des verdicts et du triage USB

Sur un poste de test, mettre à jour le clone sur `main`, fermer les opérations
actives et vérifier que `/investigation` est démonté. Préparer deux supports
jetables, dont un partitionné, avec des fichiers inoffensifs. Lancer le scan
consolidé depuis **Actions rapides**, en GUI puis en TUI.

1. Débrancher les supports de test avant la baseline, puis les brancher
   ensemble à l’invite suivante. Vérifier que les supports déjà connectés
   ne sont pas proposés. Comparer les ports, les partitions et les capacités.
2. Choisir deux entrées séparées par une virgule. Refaire le test avec
   `all` puis avec `q`. Un disque entier choisi avec ses partitions est traité
   une seule fois.
3. Débrancher un support après le triage et avant sa sélection. Vérifier
   le refus ou l’échec explicite, puis le traitement des autres sélections.
   Vérifier les montages RO, `nosuid`, `nodev` et `noexec` pendant l’analyse.
4. Brancher en même temps un smartphone en mode transfert et une clé.
   Le triage énumère le téléphone et signale l’accès non vérifié. Seul
   le stockage de bloc USB est montable dans le parcours consolidé.
   L’ancien montage MTP générique ne garantissait pas l’identité du
   périphérique choisi. PTP, ADB et iOS ne sont pas implémentés ici.
5. Scanner des fichiers sains, puis recommencer avec un document dépassant
   la limite YARA Standard. Comparer le résultat de la console, le PDF et
   `antivirus-report.json`. ClamAV peut terminer avec succès sur une analyse
   dont la couverture globale reste limitée.
6. Sur un corpus jetable, vérifier la séparation entre signature de test,
   archive chiffrée, outil potentiellement dangereux et menace. Consulter
   les codes ClamAV par exécution, les diagnostics YARA, puis les résultats
   de montage associés à chaque port.
7. Vérifier le démontage, les journaux et la restitution des protections en
   fermant Vigil. Tester tout périphérique HID expérimental dans une VM
   isolée. Le contrôle par inventaire est post-branchement et ne garantit
   pas l’interception des premières frappes.

Le JSON consolidé v2 distingue le verdict, l’exécution des moteurs et la
couverture. Les anciens index restent lisibles. Un statut global partiel
peut signaler des réserves même quand ClamAV a terminé. La CLI
`vigil antivirus scan` reste un scan direct de chemin avec les codes
ClamAV. L’acquisition conserve son propre choix source/destination et
réutilise le relevé USB commun. La sélection multiple est limitée au
parcours de montage des volumes d’investigation.
