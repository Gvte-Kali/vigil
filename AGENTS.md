# Vigil 2.0

## Branche et ordre de travail

- Travailler exclusivement sur `main`. Utiliser `vigil` comme commande publique.
- Corriger directement les anomalies signalées par l’utilisateur, ajouter les tests de non-régression adaptés et pousser sur `main` sans attendre une demande distincte de correction. Respecter les décisions de périmètre et distinguer livraison, CI et recette humaine.
- `ROADMAP.md` est l’unique feuille de route active pour les développements, les tests à réaliser et les validations humaines. La consulter avant chaque lot et l’actualiser après chaque livraison ou validation : grands jalons cochés, actions restantes, résultats et références utiles. Ne pas recréer de listes TODO parallèles ; consulter les anciennes listes uniquement dans l’historique Git.
- Distinguer une fonctionnalité livrée, un test automatisé réussi et une recette humaine validée. Ne cocher une action qu’avec une preuve adaptée ; noter le commit, l’environnement et le résultat. Une assertion CI de présentation ne remet pas en cause les essais antivirus, RAW et clonage déjà validés. Un test ignoré n’est pas un échec ni une réussite.
- Livrer par lots cohérents avec tests de non-régression et validation humaine entre phases. Conserver `tests.txt` comme journal historique des tests exécutés, non comme feuille de route concurrente.
- Priorité à l’installation Linux native et aux services Core. Stabiliser les commandes et les tester depuis la GUI avant la recette Textual. Le lanceur distingue le terminal classique et le rendu TUI par un argument. Migrer les parcours au fil de la disponibilité de leurs services. Garder la GUI Qt fonctionnelle et limiter ses évolutions aux corrections et à la compatibilité pendant la transition.

- Priorité absolue utilisateur du 8 décembre 2026 : refonte des analyses en workflows centrés sur l’affaire, selon R1–R7 de ROADMAP.md. Suspendre toute autre évolution, y compris les migrations isolées de scripts, jusqu’à validation de la refonte ; seules les corrections indispensables à la sécurité, à l’intégrité ou à ce chantier restent dans le périmètre. Construire autour du Core commun, de l’index et des résultats persistés, jamais une architecture parallèle. Ne retirer aucun parcours historique avant remplacement validé. La priorité précédente de stabilisation des scripts reste différée hors refonte. Migrer leurs affichages vers le moteur commun à étapes, par lots limités et testés, sans réécrire leur logique métier ni affaiblir les contrôles forensiques. Conserver les sorties machine, les diagnostics, les codes de sortie et les parcours déjà validés. La recette physique reste distincte des tests synthétiques.

- Standard graphique validé le 8 décembre 2026 : barre de progression mesurable verte épaisse en cellules pleines (`█` / `░`), via `ThickProgressBar` du moteur commun ; conserver le pourcentage ou compteur explicite, respecter NO_COLOR, ne jamais inventer un pourcentage pour une activité indéterminée.

## Core, interfaces et forensique

- La TUI Textual, la CLI Typer et la GUI consomment les mêmes services Core. Préserver les fonctions existantes et valider leur remplaçant avant retrait.
- Faire de Textual l’interface principale, au clavier et à la souris. Conserver le logo, Graphite/Cyan, les couleurs sémantiques et FR/EN. Intégrer le suivi des opérations en TUI, y compris en SSH et headless.
- `vigil` sans argument affiche l’aide CLI. `vigil shell` ouvre le shell interactif. `vigil tui` ouvre la TUI et `vigil gui` la GUI. Préserver `vigil --help`, `vigil --version` et les sorties JSON automatisables.
- Utiliser le triage d’« Affaire en cours » comme référence. Transmettre un contexte structuré aux opérations et revérifier identité et protections avant les opérations sensibles. Préserver `/investigation` RO, `/stockage` RW, l’accès bloc direct lorsque nécessaire, la chaîne de custody et la restauration système. Conserver les mécanismes de copie, de synchronisation et de vérification SHA-256.
- Conserver exactement deux profils antivirus (Standard et Approfondi) et les cinq statuts globaux. Ne pas réintroduire le Centre des tâches GUI. Vigil Kiosk reste un chantier séparé après stabilisation USB/AV ; ses privilèges et son service système ne doivent pas modifier la politique Analyst.
- Privilégier XDG, la détection des dépendances et les adaptateurs système. Cibler Debian, Ubuntu, Kali, Parrot, Fedora, Arch et openSUSE. Limiter les privilèges aux opérations qui en ont besoin et éviter tout daemon permanent.

## Docker et Podman

- Reporter intégralement Docker et Podman à la dernière phase de `ROADMAP.md`, après validation de la parité TUI, des protections forensiques et de la release native multi-Linux.
- Jusqu’à cette phase, exclure Dockerfile, Containerfile, images, intégration CI et travaux d’empaquetage ou de tests conteneurisés. Garder les contrats d’exécution découplés du système de lancement et développer les adaptateurs natifs requis.
- En dernière phase, traiter Docker et Podman comme une couche facultative de portabilité, de reproductibilité et d’isolation supplémentaire. L’installation, le développement, les tests et l’usage natifs restent possibles sans ces moteurs.
