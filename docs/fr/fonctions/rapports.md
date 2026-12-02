---
layout: reference
title: "Rapports et exports"
permalink: /fr/fonctions/rapports/
translation_key: fonctions-rapports
nav_order: 5
parent: "Fonctions"
---
# Rapports et exports

## À quoi ça sert ?

Présenter le périmètre des opérations, leurs résultats, les moteurs, avertissements et limites de couverture, puis conserver une trace.

## Comment l'utiliser ?

Lire le rapport Vigil consolidé depuis l'affaire ou la session. En installation complète, les PDF sont généralement sous `/opt/vigil/rapports`.

```bash
vigil cases export --help
vigil cases verify-archive --help
```

Exporter l'affaire vers une destination distincte et vérifier l'archive avant tout transfert.

## Résultat et précautions

Conserver le PDF **avec** JSON, TSV, journaux et autres sorties, lorsqu'ils existent. Un PDF seul ne certifie ni l'origine ni l'intégrité de la preuve. [Lire un rapport]({{ '/fr/premiers-pas/rapports/' | relative_url }}).


## Présentation des dossiers et des détections

Les rapports PDF affichent les dossiers de recensement et les volumes scannés par ClamAV sous forme d'**arborescence imprimable** : la hiérarchie est visible sans répéter chaque chemin complet. Les tableaux d'extensions trompeuses et d'audit de formats utilisent des cellules à retour automatique à la ligne. Les indicateurs YARA distinguent la règle et son origine ; les chemins et données détaillés restent disponibles dans les résultats structurés de l'analyse.

## Lire le PDF

- La couverture A4 regroupe la référence du rapport, l’entité, l’opérateur,
  l’affaire et la date. Le rapport antivirus affiche le verdict et la portée
  des contrôles à côté de la zone de commentaires manuscrits.
- Le sommaire cliquable et les signets mènent à la synthèse, aux sections
  d’analyse et à la validation. Le logo Vigil et le logo configuré de l’entité
  figurent dans les en-têtes.
- Les fiches antivirus rassemblent les résultats par chemin. Les niveaux de
  qualification associent un symbole au libellé et se lisent en noir et
  blanc. Le tableau des moteurs sépare disponibilité, exécution et couverture.
  L’annexe conserve un index par moteur. Une extension trompeuse se lit de
  gauche à droite, du format apparent au format détecté.
- Les arborescences et graphiques reprennent les données fournies. Un compteur
  dans l’arborescence de recensement concerne le dossier lui-même. Les limites de
  présentation sont signalées et les résultats structurés restent les
  livrables de référence.

Le rendu incorpore DejaVu lorsqu’il est disponible sur l’hôte. La couverture
Unicode dépend des glyphes présents dans la police. Sur Debian et Parrot,
`fonts-dejavu-core` fournit cette police.

Pour générer trois rapports fictifs dans chaque langue, depuis le dépôt avec
ReportLab et Pillow disponibles :

```bash
python -m scripts.pdf.demo_reports --output /tmp/vigil-pdf-demo --files 84
```


### Présentation des opérations
Les terminaux interactifs compatibles affichent des panneaux Rich et des compteurs actualisés. Les sorties intégrées conservent les événements de progression ; les journaux techniques restent disponibles. Le mode `--verbose` du scan antivirus affiche les résultats détaillés. Le rapport consolidé regroupe les découvertes par fichier, conserve les qualifications et distingue la couverture du verdict. Le logo de l’entité apparaît en grand sur la couverture lorsqu’il est configuré.
