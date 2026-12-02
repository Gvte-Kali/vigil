---
layout: reference
title: "Shell DFIR interactif"
permalink: /fr/fonctions/shell-interactif/
translation_key: interactive-dfir-shell
parent: "Fonctions"
nav_order: 8
---
# Shell DFIR interactif

Lancer `vigil shell` depuis un compte opérateur ordinaire. En terminal
interactif, `vigil` ouvre aussi le shell. Les commandes directes et
`vigil --help` restent disponibles. Dans un pipeline ou un terminal
non interactif, `vigil` seul affiche l’aide.

## Travailler dans une affaire

```text
operator "Camille Test"
cases list
use ID_AFFAIRE
evidence list
antivirus
profile deep
antivirus case-scan
```

`use` accepte l’identifiant, le nom exact ou la référence de l’affaire.
`use -` retire la sélection. Le shell transmet l’affaire et l’opérateur
courants aux commandes qui peuvent les utiliser. Les arguments explicites
priment. Avec un `--db` explicite, indiquer aussi l’identifiant de
l’affaire. Le Core revalide l’affaire au lancement de l’opération.
Le contexte et le profil antivirus sont propres à la session.

## Arborescence des commandes

| Catégorie | Exemples |
|---|---|
| Affaires | `cases list`, `cases export`, `cases verify-archive` |
| Périphériques | `devices list`, `devices mount`, `devices status`, `devices verify` |
| Preuves | `evidence list`, `evidence add`, `evidence verify` |
| Analyse | `analysis list`, `analysis run vigil.census` si une affaire est sélectionnée |
| Antivirus et YARA | `antivirus case-scan`, `antivirus status`, `antivirus yara list` |
| Acquisition | `acquisition inspect`, `acquisition image`, `acquisition clone` |
| Rapports | `reports list`, `reports antivirus`, `reports export-audit` |
| Modules et système | `modules list`, `system doctor`, `system status` |

Saisir le nom d’une catégorie pour y entrer. `tree` affiche le registre
et `help` l’aide du contexte courant. `back` remonte d’un niveau et
`home` revient à la racine. Une commande complète comme `antivirus status`
fonctionne dans tous les contextes. Pour automatiser, utiliser la commande
directe, par exemple `vigil --json devices status`.

## Supervision et raccourcis

Le bandeau fixe indique l’opérateur, l’affaire, la dernière vérification
des montages des zones Vigil et l’activité en cours. Les états inconnus,
obsolètes et en échec sont signalés. La protection des nouveaux disques
reste indiquée comme inconnue, car le shell ne supervise pas cette
politique à l’échelle de l’OS. Chaque opération garde ses contrôles.
L’analyse d’affaire utilise les sources déjà montées et les laisse montées.

Tab, Maj+Tab et les flèches parcourent les suggestions. Page précédente et
Page suivante font défiler les résultats. `status` actualise le bandeau.
`history` affiche les commandes sans données sensibles conservées en
mémoire. Les commandes comportant un nom, un identifiant, un chemin ou des
options sont exclues de l’historique. `clear` vide le panneau de résultats.
Ctrl+C annule la saisie ou interrompt une opération au premier plan si son
terminal le permet. Ctrl+D sur une ligne vide ou `exit` ferme le shell.

Certains parcours prennent temporairement la main sur le terminal pour
afficher leur dialogue, leur progression ou leur confirmation. Le libellé
de l’opération s’affiche et le shell actualise la supervision au retour.
L’acquisition conserve ses confirmations de destination et d’écrasement.
