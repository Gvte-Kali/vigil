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

## Architecture modulaire — décision du 9 décembre 2026

- Les lots M1–M10 de ROADMAP.md sont l'ordre de travail prioritaire au sein de R1–R7. Ne pas poursuivre les autres moteurs avant validation du socle, des interfaces et des pilotes. Codex peut traiter les choix réversibles et tests techniques de manière autonome ; solliciter l'utilisateur pour arbitrages structurants, recettes physiques et UX, ou incompatibilité majeure.
- SQLite est la source de vérité des résultats. Les moteurs passent exclusivement par les contrats et services Core ; aucun accès SQL arbitraire, aucun PDF direct, aucun JSON intermédiaire obligatoire. JSON versionné facultatif pour payload spécifique, échange et export. Séparer exécutions, constats, qualifications, artefacts et sélections de rapports. Préserver les données historiques et leurs schémas de lecture ; sauvegardes et migrations testées.
- Catalogue global de modules approuvés et workflows versionnés, compatible avec les affaires antérieures ; présentation déclarative et repli générique sans moteur installé. Pas de modification spécifique du Core, de la GUI, du PDF ni du schéma par moteur conforme.
- Configuration > Workflows : édition globale ; Affaire > Workflows : exécution ; Affaire > Résultats : consultation, historique, qualification et sélection. Rapports personnalisés, complets et par workflow depuis les résultats persistés, sans réanalyse. Dédupliquer les exécutions comparables selon la politique M4, jamais les sources ou périmètres distincts ; conserver les tentatives partielles et l'historique. Figer la sélection et la provenance de chaque rapport.
- Préserver toutes les garanties forensiques. Une API Python n'est pas en elle-même une isolation ; définir et tester les limites de confiance, les contrôles d'accès, l'absence de réseau implicite et les budgets de ressources. Aucun retrait historique avant remplacement validé. TUI gelée jusqu'à la fin.

## Docker et Podman

- Reporter intégralement Docker et Podman à la dernière phase de `ROADMAP.md`, après validation de la cohérence GUI/CLI, des protections forensiques et de la release native multi-Linux.
- Jusqu’à cette phase, exclure Dockerfile, Containerfile, images, intégration CI et travaux d’empaquetage ou de tests conteneurisés. Garder les contrats d’exécution découplés du système de lancement et développer les adaptateurs natifs requis.
- En dernière phase, traiter Docker et Podman comme une couche facultative de portabilité, de reproductibilité et d’isolation supplémentaire. L’installation, le développement, les tests et l’usage natifs restent possibles sans ces moteurs.
