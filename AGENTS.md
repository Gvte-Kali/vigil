# Vigil 2.0

## Branche et ordre de travail

- Exception explicite du 8 décembre 2026 : réaliser la refonte R1–R7 exclusivement sur `rework-core-modules`. Ne pas pousser sur `main`, fusionner, rebaser ou force-push sans accord utilisateur. `main` reste la référence stable. Utiliser `vigil` comme commande publique.
- Corriger directement les anomalies signalées par l’utilisateur, ajouter les tests de non-régression adaptés et pousser sur la branche de travail autorisée (`rework-core-modules` pour R1–R7) sans attendre une demande distincte de correction. Respecter les décisions de périmètre et distinguer livraison, CI et recette humaine.
- `ROADMAP.md` est l’unique feuille de route active pour les développements, les tests à réaliser et les validations humaines. La consulter avant chaque lot et l’actualiser après chaque livraison ou validation : grands jalons cochés, actions restantes, résultats et références utiles. Ne pas recréer de listes TODO parallèles ; consulter les anciennes listes uniquement dans l’historique Git.
- Distinguer une fonctionnalité livrée, un test automatisé réussi et une recette humaine validée. Ne cocher une action qu’avec une preuve adaptée ; noter le commit, l’environnement et le résultat. Une assertion CI de présentation ne remet pas en cause les essais antivirus, RAW et clonage déjà validés. Un test ignoré n’est pas un échec ni une réussite.
- Livrer par lots cohérents avec tests de non-régression et validation humaine entre phases. Conserver `tests.txt` comme journal historique des tests exécutés, non comme feuille de route concurrente.
- Priorité à l’installation Linux native et aux services Core. GUI Qt principale, CLI et shell conservés. Réutiliser le moteur graphique des scripts et ses terminaux externes. Recette GUI X11/Wayland/Hyprland en fin de projet.

- Priorité absolue utilisateur du 8 décembre 2026 : refonte des analyses en workflows centrés sur l’affaire, selon R1–R7 de ROADMAP.md. Suspendre toute autre évolution, y compris les migrations isolées de scripts, jusqu’à validation de la refonte ; seules les corrections indispensables à la sécurité, à l’intégrité ou à ce chantier restent dans le périmètre. Construire autour du Core commun, de l’index et des résultats persistés, jamais une architecture parallèle. Ne retirer aucun parcours historique avant remplacement validé. La priorité précédente de stabilisation des scripts reste différée hors refonte. Migrer leurs affichages vers le moteur commun à étapes, par lots limités et testés, sans réécrire leur logique métier ni affaiblir les contrôles forensiques. Conserver les sorties machine, les diagnostics, les codes de sortie et les parcours déjà validés. La recette physique reste distincte des tests synthétiques.

- Standard graphique validé le 8 décembre 2026 : barre de progression mesurable verte épaisse en cellules pleines (`█` / `░`), via `ThickProgressBar` du moteur commun ; conserver le pourcentage ou compteur explicite, respecter NO_COLOR, ne jamais inventer un pourcentage pour une activité indéterminée.

## Core, interfaces et forensique

- La CLI Typer et la GUI Qt consomment les mêmes services Core. Préserver les fonctions existantes et valider leur remplaçant avant retrait.
- Décision utilisateur du 8 décembre : mettre la TUI Textual en sommeil jusqu’à la fin du projet. Ne développer aucune parité ni supprimer code, dépendances, alias, tests ou chemins partagés pendant la refonte. Arbitrer le retrait uniquement en fin de projet après audit et recette GUI/CLI/terminal. Conserver Rich, moteur commun, récupération, protections, logo, Graphite/Cyan, couleurs sémantiques et FR/EN.
- `vigil` sans argument affiche l’aide CLI. `vigil shell` ouvre le shell interactif. `vigil gui` la GUI. Préserver `vigil --help`, `vigil --version` et les sorties JSON automatisables.
- Utiliser le triage d’« Affaire en cours » comme référence. Transmettre un contexte structuré aux opérations et revérifier identité et protections avant les opérations sensibles. Préserver `/investigation` RO, `/stockage` RW, l’accès bloc direct lorsque nécessaire, la chaîne de custody et la restauration système. Conserver les mécanismes de copie, de synchronisation et de vérification SHA-256.
- Conserver exactement deux profils antivirus (Standard et Approfondi) et les cinq statuts globaux. Ne pas réintroduire le Centre des tâches GUI. Vigil Kiosk reste un chantier séparé après stabilisation USB/AV ; ses privilèges et son service système ne doivent pas modifier la politique Analyst.
- Privilégier XDG, la détection des dépendances et les adaptateurs système. Cibler Debian, Ubuntu, Kali, Parrot, Fedora, Arch et openSUSE. Limiter les privilèges aux opérations qui en ont besoin et éviter tout daemon permanent.

## Docker et Podman

- Reporter intégralement Docker et Podman à la dernière phase de `ROADMAP.md`, après validation de la cohérence GUI/CLI, des protections forensiques et de la release native multi-Linux.
- Jusqu’à cette phase, exclure Dockerfile, Containerfile, images, intégration CI et travaux d’empaquetage ou de tests conteneurisés. Garder les contrats d’exécution découplés du système de lancement et développer les adaptateurs natifs requis.
- En dernière phase, traiter Docker et Podman comme une couche facultative de portabilité, de reproductibilité et d’isolation supplémentaire. L’installation, le développement, les tests et l’usage natifs restent possibles sans ces moteurs.
