# Vigil 2.0 : roadmap consolidée et reste à faire

Document de référence pour le développement et les tests de Vigil 2.0. État de référence : 6 décembre 2026 ; consolidation documentaire : 7 décembre 2026. Les éléments historiques non explicitement validés restent à arbitrer. Les phases P0 à P5 pilotent les priorités ; Docker et Podman restent en dernière phase.

## Statuts et règles de suivi

- `[x]` : validation acquise dans le périmètre et à la date indiqués ; ne pas assimiler à une validation de la dernière version.
- `[ ]` : action ou recette restante, ou statut à confirmer. Un test de non-régression ouvert ne signifie pas que la fonctionnalité est cassée.
- Les annexes importent intégralement les anciennes listes et leurs statuts ; leurs doublons et formulations historiques ne sont pas de nouvelles exigences. En cas de divergence, appliquer les priorités P0–P5 et soumettre les décisions non validées à arbitrage.
- Pour chaque validation future, consigner le commit, l'environnement, le type de test (automatique ou physique), le résultat et la preuve. Ne pas confondre livré, testé automatiquement et validé par l'utilisateur.

## Où on en est

- [x] Scan antivirus automatisé : essais réels validés par Kali.
- [x] Acquisition RAW : essais validés par Kali.
- [x] Clonage : essais validés par Kali.
- [ ] Assertion CI USB : correction de présentation et relance distinctes des validations ci-dessus.
- [ ] Contrôle YARA ignoré sur le run de référence : exécuter et consigner le résultat.

- **Antivirus fonctionnel, validé par Kali sur plusieurs essais réels.** Le scan automatisé et les deux acquisitions RAW et clonage ont été validés par l’utilisateur dans les échanges ; ne pas les présenter comme cassés ou à réimplémenter. Deux profils uniquement : Standard et Approfondi, pas de troisième profil Rapide ; conserver les cinq statuts globaux. Les cas limites relèvent de la non-régression, pas d’une remise en cause des essais réussis.
- Dernier main vérifié : 8e04bd7. CLI help, shell et localisation au vert. La CI antivirus s’arrête à tests/test_usb_triage_selection.py:81 : le test attend « [2] /investigation/b », l’écran rend « [2] · /investigation/b ». C’est une assertion de présentation ; elle ne prouve aucune panne du scan. YARA a été **ignoré sur ce run**, pas déclaré en échec. Kali confirme n’avoir pas modifié le code en local de son côté. Les anciennes références à une branche vigil-2.0 ne changent pas le fait que les livraisons consultées sont sur main ; clarifier la convention avant toute future écriture dans le dépôt.
- Codex, 744b17c : audit de phase 1, 318 tests et six workflows réussis à ce jalon ; dix PDF synthétiques FR/EN, le volumineux passe de 105 à 34 pages pour les mêmes 320 résultats. f2003ee : langue de rapport indépendante de l’interface (auto/FR/EN et option CLI). 5f84f4b : sélecteurs USB et protections préservées, recette physique distincte. f1a649d : documentation Graphite FR/EN et README réécrits. Ce sont des acquis, pas une preuve que le dernier commit passe toute la CI.
- Briques déjà livrées ou engagées : Core/SQLite affaires, preuves et audit, catalogue de modules et de signatures, Qt, Textual, Typer et shell, montage RO et stockage séparé, acquisition et SHA-256, archives, ClamAV/YARA et analyse Office/PDF/LNK, moteur de rendu commun, corrélation terminal/PDF. Terminer l’intégration et la parité, ne pas refaire les briques. Conserver le logo Vigil, le thème Graphite/Cyan, FR/EN, des libellés accessibles sans dépendre de la couleur, les sorties JSON et la commande vigil. Ne pas réintroduire le Centre des tâches GUI ; état des runs dans le Core, supervision dans le Dashboard, progression via terminaux et TUI.

## P0. Clôturer les chantiers en cours
- [ ] Réconcilier le test USB avec le rendu voulu. Vérifier séparément l’identité de l’entrée, les indices, stderr interactif et stdout machine. Relancer toute la CI antivirus, y compris le contrôle des règles YARA actuellement ignoré.
- [ ] Recette antivirus ciblée sur Parrot : fichier de test non dangereux, fichier sain, archive chiffrée, Office ancien ou non lisible, gros fichier, moteur silencieux, erreur partielle, interruption et affaire avec support déjà monté. Vérifier le traitement de l’erreur .ppt et du démontage signalés dans Vigil 4 sur la version réellement installée, sans affirmer qu’ils persistent. Garder la détection positive même si un contrôle échoue ; séparer verdict, couverture, exclusions, erreurs et codes de sortie. Comparer terminal, JSON, PDF et journaux.
- [ ] Finaliser le moteur de rendu sur les scripts restants : **maintenance antivirus ensuite**, puis recensement, analyses et opérations annexes. Ouverture/fermeture, copies locales et gestion des périphériques ont déjà été migrées au moins en partie : recette et inventaire des écarts. Vérifier « Informations complémentaires » en haut, clear après le nom de rapport, positifs dans les cadres, numéro [1] en évidence et retours à la ligne, NO_COLOR, terminaux étroits et sorties non interactives. RAW/clonage : ligne de statut dédiée, débit/phase/volume et bilan compact durée + intégrité. Compteurs et ETA seulement si mesurables.
- [ ] Recette PDF FR/EN : couverture avec logo entité en grand, logo Vigil en en-tête récurrent, nom de rapport propre, entité, opérateur, date/affaire, commentaire, signature, verdict et réserves. Sommaire, identification support avec série et RO, moteurs/signatures au début, avertissement base vieillissante et « scan incomplet » quand pertinent. Corrélation par chemin et provenance, regroupements par fichier, arborescence des extensions trompeuses, couleurs + symboles compatibles daltonisme. Mesurer la densité sur supports représentatifs, en A4 et en niveaux de gris ; conserver chemins, règles, limites, empreintes et données exhaustives dans le rapport ou une annexe référencée.
- [ ] Consolider la maintenance ClamAV/YARA : mises à jour en ligne et paquet signé hors ligne, état et âge des signatures, catalogue CLI/TUI/GUI (installation par sélection ou tout, suppression, état et logs), validation avant activation, caches vérifiés, provenance/version/empreinte, dédoublonnage, exclusion des règles obsolètes et qualification PDF/Android/virtualisation. Règles Analyst non dégradées ; correspondance générique ≠ malware. Continuer à réduire les faux positifs sur documents légitimes ; envisager clamd seulement en option après vérification. Pas de nouveau profil de scan.

## P1. Protection du poste et parité des parcours existants
- [ ] Établir la matrice GUI/TUI/CLI/shell/scripts : même service Core, contextes et résultats structurés, traduction, contrat JSON, preuve par parcours. Documenter l’écart historique sur le comportement de vigil sans argument ; garder vigil shell, vigil tui, vigil gui, --help, --version, alias compatibles, aide compacte, arborescence et autocomplétion.
- [ ] Triage et montages : identité revérifiée, /investigation strictement RO, /stockage séparé RW, lecture bloc directe pour RAW, interdiction de démonter pendant une opération, journal d’audit. Harmoniser USB et images, contrôler les formats réellement supportés (RAW/DD/IMG/ISO/E01, GPT/AFF/MTP à qualifier selon capacité). Rejouer « invalid storage context » seulement si reproductible ; tester conflit, débranchement, annulation et restauration après arrêt brutal. Contrôler SHA-256 et distinguer validation rapide d’une empreinte intégrale. Recette sur VM puis supports jetables ; le RO logiciel ne remplace pas un bloqueur matériel.
- [ ] Privilèges précis, pas de sudo général sans mot de passe, opérations sensibles bornées, analyseurs isolés, confirmations et restauration système vérifiée. Installation native : XDG, dépendances, profils d’installation, purge/réinstallation, mise à jour et diagnostic. Priorité Parrot/Debian puis Ubuntu/Kali/Fedora/Arch-Omarchy/openSUSE selon la matrice ; noter seulement ce qui a été réellement testé. Terminal, SSH/headless, X11/Wayland/Hyprland. Ne pas déclarer un bug ancien encore présent sans reproduction.
- [ ] Parité Textual : Dashboard unique ; Investigation avec Affaire en cours et Actions rapides Acquisition/Antivirus/Stockage ; Système/Configuration Entité et Catalogue. Sources, Explorateur, Preuves, Analyses, Historique, Rapports, Export dans l’affaire. Souris/clavier, sélecteur fichiers/dossiers, clic métadonnées/HEX/ASCII et ouverture externe sur copie contrôlée. Préserver la GUI Qt pendant la migration puis la raccorder au même Core ; aucune suppression sans preuve de parité.
- [ ] Affaires et preuves : export « Créer l’archive complète » réellement réimportable sur un second poste, variantes immuables, intégrité, provenance et journal, noms de copies liés au support et non « contenu ». Recetter archives et migrations sans perdre les formats anciens ni les preuves. Scanner un support d’affaire déjà monté sans le remonter/démonter.

## P2. Supervision, workflows personnalisés et recherche
- [ ] Dashboard d’enquête avec état affaire, opérateur, protections, supports, étapes faites/restantes. Historique des exécutions, file durable, suivi CPU/RAM/E/S/espace, erreurs, annulation et nouvelle tentative ; reprise/checkpoint seulement où le contrat le garantit. Pas de daemon permanent côté Analyst par défaut.
- [ ] **Éditeur de workflows dans une fenêtre** : l’utilisateur compose son scénario à partir de ses modules, au-delà de presets fixes. Sélection, ordre, paramètres, contrôle des dépendances/capacités, sauvegarde versionnée, import/export, réutilisation, annulation et reprise si sûre. Aucun privilège implicite, écriture sensible toujours confirmée, journal par étape. Ne pas commencer avant la stabilisation demandée.
- [ ] Recherche globale/indexation, filtres/tableaux avancés, tags/annotations/favoris/collections, comparaison de preuves, inventaires et acquisitions. Prolonger la corrélation AV déjà disponible vers une fiche de preuve explicable (type apparent/réel, chemins, provenance, moteurs, limites), sans double comptage ni score opaque.

## P3. Modules DFIR supplémentaires
- [ ] Par lots : registre Windows et USB, EVTX, Prefetch/Amcache/Shimcache, LNK/Jump Lists, MFT/USN, miniatures, PE et BOOTSTAT ; puis navigateurs/SQLite, EXIF et journaux Linux selon périmètre validé. Préserver contexte, provenance, tests synthétiques et lecture seule. Pas de collecte de secrets hors périmètre probatoire autorisé.
- [ ] Timeline multi-sources : provenance et nature des horodatages, UTC/fuseaux, filtres, export CSV/JSON et corrélation expliquée. Comparaison différentielle. Recherche de supprimés et récupération/carving guidé séparés des scans RO, sortie contrôlée vers /stockage, hash et traçabilité. IOC et rapports différentiels dans le backlog retenu ; STIX, Plaso/Timesketch et formats historiques supplémentaires à confirmer avant de les engager.

## P4. Industrialisation et release native
- [ ] Registre et catalogue extensibles : manifestes, capabilities, versions, dépendances, import/activation/désactivation et rollback. Pour les tiers, provenance, revue, signature et isolation avant exécution. Rapports personnalisables (module/preuve/affaire), manifestes SHA-256, exports figés et reproductibles, historique versions/signatures. Rapport HTML hors ligne, fixtures et diagnostic de performances à planifier par lot sans remplacer le PDF.
- [ ] Tests unitaires + intégration + sécurité + paquets, migration et rollback, recette sous OS cibles et doc Graphite FR/EN (installation, premiers pas, fonctions, interfaces, aide). Pas de retrait d’un parcours ancien avant parité et validation. Publier la release native d’abord. **Docker et Podman restent en dernière phase**, facultatifs et sans retirer l’installation native.

## P5. Vigil Kiosk : chantier séparé, entièrement à développer
- [ ] Libre-service séparé de Vigil Analyst : compte dédié non administrateur, session graphique verrouillée et service système privilégié limité aux opérations nécessaires. Lancer seulement après stabilisation USB/AV. Ce service appartient au kiosque et ne change pas la politique Analyst.
- [ ] Définir le parcours prêt → contrôle du support → scan protégé RO → résultat avec limites → retrait → session suivante propre. Ni shell ni navigation libre, aucun exécutable ouvert depuis le support, séparation des affaires et de la maintenance administrateur. Choisir la politique de rétention et de restitution avec Kali.
- [ ] Valider le cloisonnement et le refus d’écriture, USB composite, abandon/débranchement/crash/coupure, absence de fuite entre utilisateurs, bornes de temps/espace, journal et reprise. En cas d’échec ou d’inspection incomplète, ne pas afficher de feu vert. Poste dédié, supports jetables et pilote limité avant ouverture du service.

## Références et prochaine étape
- Dépôt et plan actif : https://github.com/Gvte-Kali/vigil/blob/main/todo.txt ; main vérifié : https://github.com/Gvte-Kali/vigil/commit/8e04bd744ce0c2cd23665a754ef4547523706fee ; job : https://github.com/Gvte-Kali/vigil/actions/runs/47131910317/job/144343604877
- Discussions historiques Vigil 1 à 4 : références conservées dans le fil de travail privé.
- Audits Codex phase 1 et documentation : références conservées dans le fil de travail privé ; [documentation publiée](https://gvte-kali.github.io/vigil/).
- Prochain lot : aligner le test USB et relancer la CI, puis finir les vérifications ciblées Parrot et la maintenance antivirus.

## Arbitrages à confirmer avec le mainteneur

- [ ] Convention de branche : `AGENTS.md` et l'ancien `todo.txt` indiquent `vigil-2.0`, alors que la branche par défaut et les livraisons consultées sont `main`.
- [ ] Comportement de `vigil` sans argument : shell interactif selon `AGENTS.md`, Textual après validation selon l'ancien plan.
- [ ] État des recettes physiques USB/RO, du démontage et de l'erreur PPT sur la version réellement installée.
- [ ] État de la migration du rendu maintenance antivirus, recensement et analyses annexes.
- [ ] État de la recette PDF FR/EN et des parcours TUI/Qt restant à valider.

## Dernière phase — Docker et Podman

- [ ] Après release native multi-Linux et validation de la parité et des protections, définir puis tester l'empaquetage facultatif Docker et Podman, documenter l'isolation et l'accès aux périphériques, et préserver l'usage natif sans ces moteurs.


---

## Annexe 1 — todo.txt

Import de la liste existante sur `main`, blob `41f2bf861110351a78f1cf79135ec78546377f06`. [Source historique](https://github.com/Gvte-Kali/vigil/blob/main/todo.txt). Statuts d'origine conservés ; les éléments ouverts historiques restent à arbitrer selon les phases actives ci-dessus.


### VIGIL 2.0 — ROADMAP ACTIVE CORE-FIRST / TUI-FIRST

Branche vigil-2.0. [ ] à faire, [x] validé avec preuve. Livrer par lots,
avec tests de non-régression et validation humaine entre les phases.

La GUI Qt existante reste maintenue comme référence de parité. Textual devient
l’interface principale au fil de la validation des parcours et de leurs services
Core. Les phases 01 à 10 se développent et se valident en installation Linux
native. Garder des contrats d’exécution découplés du système de lancement,
avec un adaptateur natif. Docker et Podman sont reportés à la phase 11.

PHASE 01 — AUDIT ET MATRICE DE PARITÉ
- [ ] Inventorier la GUI, la CLI et les scripts. Relier chaque parcours à ses
    services Core, sa traduction et une preuve de non-régression.
- [ ] Reprendre les acquis et éléments ouverts des archives ci-dessous.

PHASE 02 — CONSOLIDATION DU CORE
- [ ] Mutualiser affaires, périphériques, sources, preuves, exécution, modules,
    rapports, audit, sessions, entité et opérateurs. Typer, Textual et la GUI
    consomment les mêmes services.
- [ ] Formaliser les contextes, événements, résultats et limites de privilèges.
    Réutiliser le runner PTY et les adaptateurs natifs.
- [ ] Commencer chaque parcours Textual dès que ses services sont prêts.

PHASE 03 — SÉCURITÉ, PORTABILITÉ ET INSTALLATION NATIVES
- [x] Installer en venv utilisateur, préparer la recette isolée GUI/TUI et
    proposer les profils minimal, forensic et complet avec simulation.
- [x] Valider le plan APT Debian 13 amd64 sur une base dpkg vierge,
    l’installation du profil complet dans un venv neuf et les trois lanceurs.
- [ ] Rejouer le post-install privilégié, la purge et la réinstallation
    sur VM Parrot/Debian avec la documentation de remise à zéro.
- [ ] Valider les paquets réellement installés sur les distributions cibles.
- [ ] Utiliser XDG, détecter les dépendances et adapter l’installation native
    à Debian, Ubuntu, Kali, Parrot, Fedora, Arch et openSUSE.
- [ ] Valider l’usage local, SSH et headless, les privilèges limités, l’absence
    de daemon permanent et la restauration vérifiée après interruption.

PHASE 04 — PÉRIPHÉRIQUES ET SOURCES
- [x] Clarifier le choix USB/interne en acquisition RAW et le diagnostic des
    permissions du répertoire /stockage. Sélection explicite du rendu
    classique GUI ou des événements de progression pour la TUI.
- [ ] Valider les commandes et les parcours privilégiés via la GUI avant la
    recette TUI. Conserver un même contrat de lancement pour les deux.
- [ ] Mutualiser le triage selon la référence d’« Affaire en cours ». Transmettre
    des contextes vérifiés et empêcher le démontage pendant une opération.
- [ ] Maintenir /investigation RO et /stockage RW. Gérer plusieurs sources par
    affaire, physiques ou images RAW, DD, IMG, ISO, E01 et autres formats pris
    en charge. Préserver l’accès bloc direct pour le RAW.
- [ ] Conserver les mécanismes de copie, de synchronisation et de SHA-256.

PHASE 05 — AFFAIRES, PREUVES ET ARCHIVES
- [x] Mise à jour ClamAV en ligne (paquets et signatures) et import USB
    signé sans affaire. Actions rapides GUI/TUI avec cartes sémantiques.
- [ ] Recette des gestionnaires de paquets natifs et d’une clé de mise à jour
    officielle en VM jetable.
- [x] Base de signatures Vigil commune à FreshClam et ClamScan, sans
    repli système. Contrôle de chargement et de révision après mise à jour,
    confirmation hors ligne et état des signatures dans les rapports.
- [x] Rapport antivirus complet avec nom choisi, PDF unique, relevé USB
    et journaux ClamAV conservés. Catalogue commun GUI/TUI avec états
    incomplet, échec et résultat historique inconnu.
- [x] Arborescence des preuves locales avec provenance, nom exact, chemin
    relatif en SQLite et variantes immuables. Migration vérifiée par affaire,
    conservation du format TAR et affichage du chemin en GUI, TUI et CLI.
- [ ] Consolider migrations, preuves locales, imports et exports. Vérifier
    l’intégrité, la chaîne de custody et les restaurations entre postes.

PHASE 06 — TUI TEXTUAL ET MIGRATION FONCTIONNELLE
- [x] Premier lot Textual : tableau de bord, sélection de l’opérateur, création
    et activation d’une affaire, enregistrement et vérification de preuves,
    état des montages et catalogue. Lanceurs vigil tui et vigil gui.
    Test Textual hors écran avec création et audit SHA-256.
- [x] Shell Textual aligné sur la GUI 5644a978 : en-tête, navigation latérale,
    onglets d’affaire, thèmes TCSS et terminal intégré pour les commandes Core.
    Lanceurs supervisés vigil, vigil tui et vigil-tui.
- [x] Thème TUI compact et cartes adaptatives. Progression intégrée par étape.
    Bilan de restitution accessible depuis l’activation de la protection USB.
- [x] Sélecteur natif Textual pour dossiers, fichiers et enregistrement.
    Les destinations RAW locales sont revérifiées avant écriture.
- [x] Gestionnaire d’affaires maître-détail et catégories d’actions ordonnées.
- [x] Fermeture Textual après confirmation et actualisation automatique du
    tableau de bord. Logo Chafa agrandi dans l’en-tête.
- [ ] Recette matérielle et fin de la parité : voir docs/fr/development/tui-parity.md.
- [ ] Migrer Dashboard, Investigation (Affaire en cours, Actions rapides) et
    Système (Entité, Catalogue). Intégrer Sources, Explorateur, Preuves,
    Analyses, Rapports, Historique et Export à l’affaire active.
- [ ] Couvrir la matrice complète, dont RAW/clonage, images forensiques,
    métadonnées/HEX/ASCII, presets et multi-scans, antivirus, signatures,
    listes USB, catalogue et diagnostic.
- [ ] Conserver logo, Graphite/Cyan, couleurs sémantiques et FR/EN. Rendre
    menus, formulaires, tableaux, arborescences et fenêtres modales utilisables
    au clavier et à la souris dans un terminal redimensionnable.
- [ ] Intégrer sorties, progression, confirmations, erreurs et résultats dans
    Textual, sans émulateur externe obligatoire.
- [ ] Après validation, vigil et vigil tui lancent Textual, vigil gui ouvre
    la GUI. Préserver --help, --version et les sorties JSON de Typer.

PHASE 07 — PARITÉ ET STABILISATION NATIVES
- [x] Navigation GUI/TUI commune, onglets Entité, Système et Catalogue
    sous Configuration, diagnostic hors du tableau de bord et préférence
    de terminal partagée.
- [x] Vérifier le shell Qt, les dialogues, les lanceurs et les intégrations
    Core sur fixtures. Documenter la recette Parrot/Debian et Arch/Omarchy
    et consigner les backends réellement testés dans tests.txt.
- [ ] Rejouer la recette interactive complète sous Hyprland/Omarchy et tester
    les parcours privilégiés en VM sur supports jetables.
- [ ] Valider chaque parcours de la matrice avec et sans affaire active selon
    le parcours. Rejouer conflits, débranchements, interruptions et restitution
    sur les distributions cibles.
- [ ] Faire valider la parité avant tout retrait d’un composant historique.

PHASE 08 — MODULES ET FONCTIONS FORENSIQUES SUPPLÉMENTAIRES
- [ ] Reprendre les modules et formats du backlog via le catalogue et le Core.

PHASE 09 — ADAPTATION DE LA GUI AU CORE
- [ ] Raccorder la GUI au même Core après validation de la TUI. Limiter les
    évolutions Qt aux corrections et à la compatibilité durant la transition.

PHASE 10 — INDUSTRIALISATION ET RELEASE NATIVES
- [ ] Valider installation, mise à jour, reprise et diagnostic sur les
    distributions cibles. Publier la release native et valider stabilité,
    parité TUI et protections forensiques avant la dernière phase.

PHASE 11 — DERNIÈRE PHASE : DOCKER ET PODMAN FACULTATIFS
- [ ] Commencer après validation de la release native multi-Linux. Définir les
    usages de portabilité, de reproductibilité et d’isolation supplémentaire,
    puis l’empaquetage, les tests et la documentation facultatifs.
- [ ] Vérifier l’isolation et l’accès aux périphériques. Garder l’installation,
    les tests et toutes les fonctionnalités natives sans Docker ni Podman.


### ROADMAP PRÉCÉDENTE, RECETTES ET BACKLOG — ARCHIVES INTÉGRALES

L’ordre des phases actives ci-dessus s’applique à la reprise de ces tâches.


### VIGIL 2.0 — ROADMAP PRINCIPALE
- [ ] à faire / [x] validé avec preuve. Une phase à la fois, validation humaine
avant la suivante. SPECIFICATIONS.md et AGENTS.md définissent la cible.
Logo original obligatoire. Qt Widgets FR/EN Graphite/Cyan. Aucun daemon
permanent : processus locaux démarrés automatiquement. Catalogue communautaire
GitHub officiel séparé (Gvte-Kali/vigil-modules, nom proposé).
Les anciennes règles d'intégration GUI statique ci-dessous sont historiques :
la cible utilise des manifestes et adaptateurs, sans supprimer les acquis.

CHANTIER INTERFACE ET TERMINAUX — RECETTE CIBLÉE
- [x] Contexte autonome du stockage et sélection explicite de l’opération.
- [x] Présentation commune RAW/clonage et statut de synchronisation en TTY.
- [x] Terminal externe avec préférence et résultat de la commande enregistré.
- [x] Centre des tâches retiré de la GUI. Runner PTY conservé dans le Core.
- [x] Palette partagée, logo intact, onglets horizontaux et zones défilantes.
- [x] Bannière des scripts avec Chafa et le SVG original. Paquet déclaré au post-install.
- [ ] Recette visuelle de la bannière Chafa sur Parrot après installation.
- [x] Acquisition RAW et clonage : triage USB HID avant sélection et contrôle de l’identité USB avant accès bloc.
- [x] Stockage rapide : contrôle HID et blacklist du support sélectionné avant le passage RW.
- [ ] Recette VM du triage d’acquisition et de stockage, y compris support composite et rendu Chafa après sudo.
- [x] En-tête du montage sur une ligne, terminaux plus hauts et aperçu des preuves locales par identifiant.
- [ ] Recette Parrot de la hauteur du terminal et du double-clic hors support.
- [x] Ouverture du dossier local de l’affaire et affichage des chemins des copies. Terminaux compatibles à 44 lignes.
- [x] Nom lisible des dossiers d’affaires et migration vérifiée par fixture SQLite. Activation explicite dans le sélecteur.
- [x] Gestionnaire d’affaires Qt avec modèle filtrable, inspecteur, création et suppression contextualisée.
- [x] Archives d’affaires v3 vérifiables et restaurables par Qt et CLI, lecture v2 et migration SQLite 5.
- [x] Commande officielle vigil, migration des lanceurs connus et séparation de la GUI.
- [x] Lanceur système vigil-gui publié par le post-install et la mise à jour des lanceurs.
- [x] Bilan de sortie Qt normal et anormal, reçu hotplug et nouvelle tentative ciblée. Tests synthétiques.
- [ ] Recette VM de la restauration udev et du terminal après arrêt inattendu.
- [x] Supervision des opérations suivies, bilan détaché avec repli et journal des sessions interrompues.
- [x] Explorateur Qt avec aperçu au clic, ouverture externe sur copie et journalisation.
- [ ] Recette VM des fermetures d’environnement graphique et de la récupération udev concurrente.
- [ ] Recette de transfert entre deux postes et de reprise après arrêt brutal en VM.
- [x] Le texte d’attente de l’inspecteur disparaît dès la sélection d’une affaire, sans attendre le prochain cycle Qt.
- [x] Gestionnaire d’affaires sans défilement des actions, avec menu d’import unique et validation séparée.
- [ ] Recette native du gestionnaire sous Parrot, X11, Wayland et Hyprland.
- [x] Langue de la GUI transmise aux terminaux et à l’acquisition après sudo. Premiers messages FR/EN.
- [ ] Traduire les messages spécifiques des scripts historiques, les outils de maintenance et les PDF. Recette FR/EN complète.
- [x] Accueil, explorateur, catalogue, entité et actions rapides remaniés.
- [ ] Recette manuelle des terminaux sous Parrot, Hyprland, Wayland et X11.
- [ ] Recette opérateur non destructive des montages et de l’acquisition.
Voir docs/fr/development/cahier-des-charges-interface.md.

PHASE 00 — AUDIT
- [x] Inventaire scripts, GUI, CLI, dépendances, privilèges, formats, logo/hash.
- [x] Matrice de parité et 27 exigences, risques, architecture, migration.
- [x] Baseline de tests sûrs, décisions recensement/index/formats inconnus.
- [x] Plan catalogue communautaire, signature et isolation ; plan phase 01.
- [ ] Validation humaine.

PHASE 01 — SECURITE
- [ ] Broker privilégié limité ; suppression NOPASSWD générique.
    Post-install sans génération NOPASSWD. Transition manuelle administrateur
    documentée. Helper candidat ext4 avec sélection USB et verrouillage RO
    dans le terminal Qt sous sudo interactif. Erreurs bloc et montage
    distinguées. Le helper reste expérimental ; Qt lance provisoirement
    les scripts de montage/démontage 1.0 dans le terminal par défaut,
    avec contexte affaire/opérateur. Le scan rapide 1.0 utilise une
    affaire technique Scan antivirus masquée et un dossier de résultats
    par exécution. Détection des montages directs et imbriqués, accès aux
    rapports consolidés depuis Actions rapides.
    Depuis Affaire en cours, recensement automatique après montage
    réussi et vérification d’identité et des protections RO. Le montage
    d’affaire verrouille et vérifie aussi le disque parent avant une
    partition, et refuse un disque déjà monté. Aucun index
    de recensement dans le parcours antivirus rapide. Les erreurs de lecture
    sont conservées dans l’index partiel avec les entrées accessibles.
    Au démontage depuis Qt, comparaison SHA-256 par montage des chemins
    relatifs et des contenus lisibles. Une lecture incomplète ou une
    référence d’un autre montage donne un résultat non vérifiable.
    Actions rapides : montage et démontage du stockage 1.0 dans le
    terminal par défaut avec opérateur Qt et journal local. Confirmation
    avant montage RW et refus d’un disque déjà utilisé. Préparation ciblée
    de /stockage en root:root 0755, réutilisée par le post-install.
    Actions rapides : clonage bloc vérifié et image RAW locale ou sur
    partition USB montée temporairement dans un espace de montage privé.
    Bannière Vigil et groupes de disques et partitions en couleurs, avec
    la palette et les séparateurs des scripts de montage.
    Accueil regroupe ressources, périphériques, zones de montage, activité
    de l’affaire et diagnostic des outils. Ressources à 5 s, inventaire à 2 s.
    Les actions rapides sont regroupées en panneaux adaptatifs.
    Le choix du dossier RAW local se fait dans la boîte de dialogue système.
    Acquisition : invite de branchement après sélection de la source,
    inventaire renouvelé et RW temporaire sur la destination confirmée.
    Progression en pourcentage et en octets pour la copie et la relecture.
    Étapes de synchronisation, de relecture et de démontage affichées
    avec rappel périodique si la destination tarde à répondre.
    Protection à chaud des disques physiques via udev pendant une session
    autorisée au démarrage. Restauration des modes bloc et de l’automontage
    après la dernière session, avec vérification d’identité.
    Bannière et explication FR/EN avant l’autorisation sudo au démarrage.
    Recette Parrot du verrouillage avant UDisks et de sa restauration ouverte.
    Recette en VM ouverte.
    Revue des accès dans docs/fr/development/permissions-audit.md.
    Le post-install prépare /investigation vide et démonté en root:root 0755.
- [x] Remplacer pickle checksafe par du TSV borné (c5dc118 ; fixtures unittest).
- [ ] Protection bloc/montage et MTP distinct.
- [ ] Validation des destinations et identités ; contexte immuable par run.
- [ ] Préserver custody, résultats et exports ; tests négatifs et rollback.
    Recensements antérieurs conservés et noms distincts. Isolation des chasses
    et publication vérifiée des exports ouvertes.
- [ ] Validation humaine.

PHASE 02 — CORE
- [ ] Package Python indépendant de Qt ; contrats résultats/événements.
- [ ] Registre, manifestes YAML validés, capabilities et dépendances.
    Registre initial de neuf analyses, validation et diagnostic PATH
    disponibles (381b98f). Schéma complet et contrôle des capacités ouverts.
- [ ] Runner local automatique, adaptateurs scripts, CLI Typer.
    CLI installable (381b98f) et transport PTY interactif testé sur fixture.
    Premier adaptateur Qt pour la consultation census SQLite en lecture seule,
    avec affaire/opérateur et événements d’audit. Autres adaptateurs et
    contrat d’exécution commun ouverts.
- [ ] Préserver presets, multi-scans et recherche autonome ; tests de parité.
- [ ] Validation humaine.

PHASE 03 — AFFAIRES ET PREUVES
- [ ] SQLite migrations, affaires, opérateurs, preuves, runs et audit.
    Base v1 initialisée transactionnellement, affaires, opérateurs, preuves
    et audit disponibles (381b98f). Choix explicite de l’opérateur au
    lancement de Qt, fixé pour la session. Persistance des runs ouverte.
- [ ] Import anciens projets sans perte, SHA-256 et contrôle intégrité.
- [ ] RAW/E01 existants RO, partitions et nettoyage ; AFF selon capacité.
    Inspection RAW MBR primaire et SHA-256 testés sur image synthétique,
    sans montage. GPT, E01, AFF et ouverture de partition restent ouverts.
- [ ] Validation humaine.

PHASE 04 — WORKSPACE QT ET MODULES
- [ ] QMainWindow, navigation, logo original, FR/EN, Graphite/Cyan, densité.
    Workspace PySide6, logo original, Graphite/Cyan et bascule FR/EN persistante
    testés hors écran. Actions principales mises en évidence et sélecteur
    à deux boutons avec drapeaux. Densité et recette graphique sur Parrot ouvertes.
- [ ] Dashboard, Cases, Evidence, Modules, Settings ; migration progressive.
    Affaires, preuves de type fichier, diagnostic et registre en lecture seule
    accessibles en Qt. Accueil avec inventaire bloc et état des deux zones
    de montage, cartes système pleine largeur, recherche locale et affaire
    activée par confirmation explicite au cours de chaque session. Vigil
    démarre sans affaire active et ignore les anciennes sélections enregistrées.
    Navigation verticale groupée, fenêtre initiale élargie selon l’écran
    et cartes du tableau de bord en grille.
    Les détails de partition sont repliés par défaut et l’inventaire
    distingue disques, partitions et états de montage par couleur.
    Fermeture confirmée et sauvegarde contrôlée. Instantané des modes bloc
    au lancement, blocage si une zone est montée et confirmation explicite
    si le mode bloc diffère de l’instantané. Le dialogue
    précise disque/partition et vérifie le mode RO/RW choisi. Les futurs modules
    doivent enregistrer leurs modifications dans leur affaire avant fermeture.
    La fermeture vérifie les montages directs et imbriqués dans /investigation
    et /stockage sans comparer les modes bloc au démarrage.
    Menus dépliants cyan avec hauteur des titres vérifiée en Qt, Affaire en cours et page Actions rapides
    avec cartes compactes, icônes et descriptions Antivirus et Stockage.
    Le terminal du scan affiche son code de sortie avant fermeture.
    Terminaux système pour les opérations ClamAV, FreshClam et stockage.
    Diagnostic AppArmor documenté pour la configuration FreshClam
    locale sur Parrot. Post-install Qt, données de travail et signatures sous
    /opt/vigil, exception AppArmor limitée aux signatures. Le démarrage
    éditable sous /opt et les préférences Qt utilisent aussi data/state.
    Copie des PDF antivirus vers le dossier commun. Recette cible à faire.
    Lecture de l’état RO bloc au démarrage. Montage via le broker
    et migration des autres modules interactifs restent ouverts.
    Accueil centré sur les données réelles de l’affaire avec inventaire.
    Affaire en cours utilise des onglets horizontaux pour Explorateur,
    Preuves, Analyses, Journal, Rapports et Export. L’état de /investigation
    reste visible et les opérations de montage utilisent le terminal externe.
    Configuration d’entité Qt compatible avec system.json et les PDF 1.0.
    Création explicite d’un opérateur depuis la fenêtre de démarrage.
    Checklist de recette à la racine dans tests.txt.
- [ ] Gestionnaire local : import, activation, désactivation, versions.
    Catalogue des modules intégrés avec fiches et création d’un squelette
    local. Installation, versions et activation restent ouvertes.
- [ ] Catalogue officiel séparé : index, recherche, cache, revue et CI.
- [ ] Téléchargement vérifié, signature, staging, rollback, isolation ;
    aucune exécution communautaire tant que les protections sont absentes.
- [ ] Validation humaine.

PHASE 05 — TACHES
- [ ] File persistante, progression réelle ou indéterminée, logs, annulation.
    Centre intégré pour les commandes PTY de la session, sortie en direct,
    codes retour et annulation. File durable et relance restent ouvertes.
- [ ] Historique, reprise/checkpoints ou nouvelle tentative, crash recovery.
    Journal d’audit Qt filtrable et paginé par affaire. Historique complet
    des runs, tentatives et reprise après interruption à réaliser.
- [ ] CPU/RAM/I/O/espace disque ; fermeture contrôlée sans daemon.
- [ ] Validation humaine.

PHASE 06 — INVESTIGATION
- [ ] Explorer paginé, index census validé, aperçu inerte, export contrôlé.
    Explorateur Qt : fichiers enregistrés et montages système RO sous
    /investigation, dossiers chargés à l’ouverture et aperçus inertes.
    Sélection multiple et menu contextuel pour enregistrer les preuves
    ou calculer et comparer leur SHA-256, y compris dans les dossiers montés.
    Lorsqu’un montage est visible, une preuve enregistrée y apparaît une
    seule fois dans l’explorateur et reste listée dans Preuves.
    L’explorateur conserve l’arborescence et la sélection après ajout.
    Copies privées mode 0400, SHA-256, aperçu hors ligne depuis la copie,
    export complet tar.gz et manifestes.
    La recherche et la gestion des affaires sont dans le sélecteur du titre.
    Retrait de la liste avec trace d’audit ou suppression intégrale des
    données locales, avec deux validations dans les deux parcours.
    Export partiel signalé pour les preuves anciennes sans copie locale.
    L’index census reste consultable séparément dans Analyses.
    Suppression ciblée des copies de preuve avec confirmation et audit.
    Preuves en arborescence avec colonne SHA-256 et état vide explicite.
    Ouverture du dossier local dans le gestionnaire de fichiers et accès
    direct à l’aperçu. Copie publiée après fermeture du descripteur d’écriture.
    Vérification et copie du résultat depuis le menu de l’explorateur.
    Les analyses intégrées, dont le scan ClamAV, lancent les scripts
    historiques en lecture seule et écrivent dans un dossier par exécution.
    Les PDF sont copiés sous rapports/ et triables par date, analyse ou nom.
- [ ] Recherche FTS5, tags, annotations, favoris, collections.
- [ ] Tableaux avancés, filtres, tri, colonnes, export.
- [ ] Validation humaine.

PHASE 07 — ARTEFACTS
- [ ] Registre, USB, EVTX, MFT, USN, LNK, thumbs, PE, BOOTSTAT.
- [ ] Timeline interactive, provenance, fuseaux et corrélation explicable.
    Les événements de custody UTC sont consultables dans le Journal d’affaire.
- [ ] Carving guidé séparé, destination contrôlée, hashes, custody.
- [ ] Validation humaine.

PHASE 08 — RAPPORTS ET RELEASE
- [ ] Rapports personnalisables module/preuve/affaire ; manifeste SHA-256.
    Export JSON de l’affaire, des métadonnées et de l’audit avec SHA256SUMS
    validé. Les PDF historiques sont accessibles dans la vue Rapports PDF
    de l’affaire. Le générateur ClamAV a été vérifié sur un journal
    synthétique. PDF personnalisables et périmètre complet encore ouverts.
- [ ] Export figé et vérifié ; tests intégration, sécurité, GUI et installation.
- [ ] Vérifier F01–F27, parité, logo, docs, migration et rollback.
- [ ] Retirer Tkinter seulement après parité et accord ; release sur accord.
- [ ] Validation humaine.

BACKLOG HISTORIQUE : conservé intégralement ci-dessous. Les axes non retenus
dans les 27 fonctionnalités restent à arbitrer, pas à implémenter d'office.


### VIGIL — RESTE À FAIRE


Déjà livré (retiré de ce fichier) : recensement SQLite + dédoublonnage +
checksafe (vigil_census.sh), projet obligatoire sauf antivirus, chaîne de
custody unifiée, orchestrateur vigil_scan_all.sh, export du projet
(vigil_export_project.sh), scan ClamAV natif (--scan-archive=yes explicite,
--alert-encrypted, plafond 2047M, PDF consolidé).

Convention : [ ] à faire / [x] fait. Numérotation = ordre suggéré d'exécution.

RÈGLES À RESPECTER (inchangées, pour tout nouvel axe) :
1. Triangle des zones : /investigation (RO, jamais écrit) — /stockage (RW,
   fichiers de travail/récupération) — /opt/vigil/rapports (sortie PDF).
   Toute récupération/carving écrit dans /stockage, pas sur le support.
2. Chaîne de custody : chaque nouvelle analyse logge via le mécanisme
   existant (chain_of_custody.log + actions.log via log_action()).
   Conserver l’opérateur et le projet quand le parcours l’exige dans le
   contexte propre à chaque exécution (voir chantier C).
3. Rapport PDF : réutiliser scripts/pdf/vigil_pdf.py comme les autres
   analyses (stats avant la liste, SHA-256 par fichier, chemins conservant
   la racine de partition).
4. Orchestrateur : les nouvelles analyses de fichiers PRÉSENTS (lecture
   seule) s'ajoutent à vigil_scan_all.sh. Le carving / undelete est une
   action distincte (écriture) — JAMAIS dans l'orchestrateur de scans.
5. Chaque module = nouveau script dans scripts/analyse/ + entrée GUI
   (vigil_tools_gui.py, SCRIPTS + tag device si spécifique) + doc
   (docs/analyse-forensique/<module>.md + entrée README de la catégorie).


### CHANTIERS TRANSVERSAUX — FIABILISER L’EXISTANT


Ordre suggéré : sécuriser le poste, vérifier la protection des sources,
isoler les exécutions, puis intégrer leur suivi à l’interface.

--- A. Privilèges et bases checksafe
- [ ] Remplacer les règles NOPASSWD globales par des opérations limitées au
    groupe vigil-operators. Installer le programme privilégié sous contrôle
    de root et valider chaque action, périphérique et destination.
- [ ] Remplacer la lecture des bases pickle de /stockage par un format
    validé (SQLite ou TSV) en conservant le filtrage par nom et empreinte.

--- B. Protection effective des supports
- [ ] Ajouter un mode strict pour les supports bloc : vérifier le verrouillage
    bloc et les options de montage avant d’autoriser l’analyse.
- [ ] En mode triage, signaler explicitement si le montage est en lecture
    seule sans verrouillage bloc confirmé. Afficher un état distinct pour
    MTP. Reporter les protections vérifiées dans le bilan et le PDF.

--- C. Contexte d’exécution, conservation et export
- [ ] Attribuer à chaque analyse un identifiant et un dossier dédiés.
    Figer au lancement l’opérateur, le projet éventuel, l’identité du
    support et les paramètres, puis transmettre ce contexte aux scripts
    et au journal de traçabilité.
- [ ] Conserver les recensements successifs et isoler chaque recherche de
    menaces. Une relance doit préserver les résultats précédents ainsi
    que les livrables récupérables après un échec.
- [ ] Construire l’export à partir d’un ensemble figé de livrables. Vérifier
    la cohérence de l’archive et du manifeste avant de publier le lot.

--- D. Suivi des analyses dans Tkinter
- [ ] Réutiliser les scripts existants et afficher dans Vigil la progression,
    les erreurs et les liens vers les rapports et autres résultats.
- [ ] Afficher pour chaque outil un état terminé, partiel, échoué ou ignoré.
    Reporter dans l’interface et le PDF les compteurs de fichiers examinés
    et ignorés quand ils sont disponibles, ainsi que les limites de ClamAV
    (archives ou fichiers écartés, par exemple).


### NOUVELLE FONCTIONNALITÉ — ANALYSER UNE IMAGE DISQUE EXISTANTE
- [ ] Ajouter un parcours pour ouvrir une image RAW ou E01 en lecture seule,
    enregistrer son empreinte SHA-256 et choisir la partition à examiner.
- [ ] Réutiliser le recensement et les analyses existantes. Enregistrer
    l’identité de l’image et de la partition dans la traçabilité et le
    rapport, puis libérer les montages et périphériques associés en fin
    d’opération ou en cas d’échec.


### AXE 0 — DÉCISIONS EN SUSPENS « RECHERCHE DE MENACES » (PRIORITÉ MAXIMALE)

Contexte : phase 4 livrée (recensement + audit ext/MIME + binwalk ciblé +
ClamAV + PDF consolidé via vigil_malware_hunt.sh). Trois décisions restent à
trancher avant de continuer sur ces axes.

--- 0.1. Recensement automatique après montage simple
- [ ] Décider puis implémenter : lancer vigil_census.sh automatiquement après
    chaque montage d'un périphérique dans /investigation (via
    vigil_usb_mount.sh), ou rester sur le recensement explicite uniquement
    (recherche de menaces, GUI analyse).
- [ ] Si oui : conserver les recensements précédents (voir chantier C) et
    laisser l'opérateur choisir de générer ou non le PDF du recensement.

--- 0.2. Rebrancher les scripts d'analyse sur l'index census
- [ ] Décider puis implémenter : les scripts d'analyse (images, office,
    audio, vidéos, archives, crypto, entropy, bigfiles, faces) lisent
    l'index SQLite/TSV du recensement (via vigil_census_query.py) au lieu
    de refaire leur propre find + file sur /investigation.
- [ ] Bénéfice : un seul passage file/hash sur le disque, résultats
    cohérents entre rapports, gain de temps sur les gros volumes.
- [ ] Point d'attention : garder le comportement standalone (sans index) si
    aucun recensement n'existe pour le projet courant.

--- 0.3. Fichiers non identifiables / extension absente (cas Windows)
- [ ] Décider puis implémenter : actuellement seuls les octet-streams à forte
    entropie et les mismatch ext/MIME sont audités. Les fichiers sans
    extension ou au format non identifiable ne sont pas remontés.
- [ ] Pistes à évaluer : whitelist des extensions système Windows, détection
    de contenu texte/unicode, traitement par entropie seule.


### AXE 1 — PRESETS D'ANALYSE


Objectif : un preset = une sélection pré-enregistrée de scripts à exécuter
ensemble. Corriger d'abord la logique de filtrage, puis les presets
personnalisés, puis normaliser les noms AVANT d'ajouter les nouveaux modules
(les modules des axes suivants hériteront du bon nommage).

--- 1.1. Corriger la logique des filtres/presets Windows et XBOX 360
- [x] Le filtre GUI « Windows » doit afficher : scripts GÉNÉRIQUES (sans tag
    device) + scripts taggés windows — livré (commit 03ec406).
- [x] Idem filtre « XBOX 360 » : génériques + taggés xbox360.
- [x] Conserver « Tout afficher » (tous) et « Générique » (sans tag) tels quels.

--- 1.2. Presets personnalisés
- [x] Sauvegarde dans $VIGIL_BASE/data/presets.json
    (format : {"nom_preset": ["analyse/script1.sh", ...]}) — livré
    (commit c5a7162).
- [x] Interface GUI des presets (refondue en fenêtre dédiée en 1.4).
- [x] Sélection d'un preset = cocher automatiquement les analyses
    correspondantes puis lancer le multi-scans avec ces scripts uniquement.
- [x] Pré-remplir presets système (non supprimables) : « Windows » = tous les
    génériques + tous les taggés windows ; « XBOX 360 » = génériques + xbox360.

--- 1.3. Normaliser les noms des scripts
- [x] Convention : vigil_<catégorie>_<action>.sh (ex : vigil_usb_history.sh,
    vigil_ntfs_mft.sh, vigil_evtx.sh).
- [x] Appliquer à TOUS les scripts existants (renommer + mettre à jour tous
    les appels : vigil_scan_all.sh, GUI SCRIPTS, docs) — livré (commit
    24a0536) ; les docstrings Usage des scripts renommés utilisent $0,
    rien à corriger.
- [ ] Vérifier que chaque script a une catégorie claire et un tag device
    correct (windows / xbox360 / absent = générique) — à reprendre à
    CHAQUE nouveau module des axes suivants.

--- 1.4. Refonte ergonomique multi-scans : tableau + fenêtre presets
- [x] Section « Lancer plusieurs scans » : remplacer la liste de cases à
    cocher par un tableau (Treeview) — colonnes ✓ / Analyse / Périphérique,
    clic sur la ligne pour cocher/décocher, boutons Tout cocher / Tout
    décocher, état persistant entre changements de filtre.
- [x] Corriger le bug d'application des presets : le combo était réinitialisé
    avant lecture de la sélection (le 1er preset était toujours appliqué).
- [x] Presets dans une fenêtre dédiée « Gérer les presets… » : liste
    (nom/type/nombre d'analyses), Appliquer, Supprimer, et création en
    cochant les analyses un par un (tous filtres confondus) + nom.
- [x] Appliquer un preset bascule le filtre sur « Tout afficher » et coche
    exactement ses analyses : la sélection lancée est toujours visible.
- [x] Custody : le nom du preset n'est journalisé que si la sélection
    correspond encore au preset appliqué (décocher manuellement annule
    la mention preset=).
- [x] Panneau « Paramètres des analyses cochées » sous le tableau :
    reconstruit dynamiquement à chaque coche/décoche ; paramètres partagés
    regroupés en une ligne ; dossiers avec bouton Parcourir ; les options
    cochées sont passées aux scripts au lancement (--pdf exclu : le PDF
    consolidé est déjà généré par le multi-scans).
- [x] Fenêtre presets agrandie (880x760, min 760x600) avec barre de
    défilement verticale + molette (X11 Button-4/5 et MouseWheel) ; les
    Treeview gardent leur défilement interne.


### AXE 2 — MODULES FORENSIQUES PRIORITÉ 1 (fichiers présents, lecture seule)


Tous sur le patron Vigil : bannière, couleurs, final_pause, fail,
dépendances, custody (log_action start/success/error), rapport PDF,
options --pdf/--no-pdf. Sources = binaires scalpel (scalpel/bin/).
L'ordre ci-dessous = ordre d'exécution suggéré.

--- 2.0. Triage USB anti-Rubber Ducky (intégré au montage) — LIVRÉ[x] vigil_usb_mount.sh : baseline USB (périphériques débranchés,
    validation Entrée) puis scan après branchement des périphériques à
    analyser (validation Entrée + décompte 10 s avec barre).
- [x] Détection des périphériques apparus avec interface clavier HID
    (bInterfaceClass=03, sous-classe 01) : affichés dans la liste des
    périphériques comme NON MONTABLES, frappes bloquées (déliaison du
    driver usbhid).
- [x] Whitelist de sécurité : un périphérique DÉJÀ VU à la baseline
    (même port sysfs ou même n° de série) n'est JAMAIS traité comme
    nouveau ni bloqué — le clavier/souris de travail restent
    fonctionnels même s'ils sont restés branchés.
- [x] BLOCAGE PAR DÉFAUT de tout clavier HID non whitelisté apparu au
    branchement (plus de confirmation interactive : les Entrées en
    tampon pendant le décompte ne peuvent plus déclencher un mauvais
    choix). Le clavier/souris de travail débranchés puis rebranchés
    doivent être ajoutés à la whitelist via la GUI USB (ci-dessous)
    pour rester fonctionnels.
- [x] Décompte d'attente noyau porté à 10 s avec barre de progression
    ([####      ] N s) et purge du tampon clavier à chaque seconde
    (les Entrées anticipées sont jetées, jamais réutilisées).
- [x] Whitelist/blacklist persistantes dans data/usb/whitelist.txt et
    data/usb/blacklist.txt (une entrée VID:PID ou n° de série par
    ligne) : un clavier whitelisté n'est jamais bloqué ; un
    périphérique blacklisté est bloqué d'office (authorized=0,
    non montable) et signalé dans le PDF de triage ; cas « seul
    périphérique = blacklisté » → fin propre après le PDF.
- [x] GUI « Périphériques USB » (Accueil > Configuration) : inventaire
    des périphériques USB connectés (port, fabricant/produit, VID:PID,
    n° de série, interface clavier, statut), boutons
    Whitelister/Blacklister, édition manuelle des deux listes.
- [x] Rapport PDF dédié (kind=usbhid) : descripteurs complets du
    périphérique + alerte clavier + compteur/statut « protégés par
    l'utilisateur », copié dans le dossier du projet.
- [x] Touche « r » à l'écran de sélection : rafraîchit la liste lsblk
    (périphérique lent à se détecter), réaffiche la liste complète
    (montables + HID non montables).

--- 2.1. Historique USB Windows — vigil_usb_history.sh
- [ ] Sources : scalpel.usb + scalpel.usb.registry + scalpel.usb.setupapi +
    scalpel.usb.vidpid (usb.ids pour VID/PID -> vendor/product).
- [ ] Sortie : rapport PDF tabulaire (date, périphérique, n° de série,
    description, première/dernière connexion).
- [ ] Détection des ruches surnuméraires (conteneur/sauvegarde).
- [ ] Croiser avec vigil_evtx.sh (2.4) quand il existera : installation de
    périphérique USB dans les journaux.

--- 2.2. Frise chronologique + intégrité des dates — vigil_timeline.sh
- [ ] Sources : scalpel/bin/timeline + regtimeline.
- [ ] Histogramme mtime/ctime par période (PDF : graphique + tableau).
- [ ] Alerte dates postérieures à aujourd'hui (indicateur d'altération) :
    liste des fichiers concernés dans une section dédiée du rapport.
- [ ] Consommer l'export TSV du recensement (vigil_census.sh) si présent pour
    éviter un double parcours du support.

--- 2.3. Registre Windows — vigil_registry.sh
- [ ] Sources : regdump/regdump.utc + reg_value + scalpel.registry.flush.
- [ ] Dump / lecture des ruches (SYSTEM, SOFTWARE, SAM, NTUSER.DAT) présentes
    dans l'arborescence scannée.
- [ ] Extraction ciblée : USBSTOR, MountedDevices, Run/RunOnce, Shutdown,
    récents (UserAssist si exploitable).
- [ ] Socle des autres modules (USB history, timeline registre) : livrer
    AVANT 2.1/2.2 ou en parallèle (les scripts s'appuient sur regdump).

--- 2.4. Journaux d'événements evtx — vigil_evtx.sh
- [ ] Sources : evtxfiles + evtx2tsv + scalpel.evtx.system.onoff +
    scalpel.evtx.bits.download.
- [ ] Inventaire des .evtx présents + export TSV (evtx2tsv).
- [ ] Boot / arrêt (on/off) : tableau des démarrages/extinctions.
- [ ] Installation de périphériques USB (croisement 2.1).
- [ ] Téléchargements BITS (croisement 3.2 navigateurs si pertinent).

--- 2.5. MFT NTFS — vigil_ntfs_mft.sh
- [ ] Source : scalpel.ntfs.mft (+ mftdump/mftparse si embarqués).
- [ ] Entrées MFT : fichiers présents ET supprimés, timestamps, chemins.
- [ ] Rapport PDF : stats (entrées, fichiers supprimés) + liste.
- [ ] Complément du carving (AXE 4) : les fichiers supprimés listés ici
    orientent la récupération.

--- 2.6. Journal USN — vigil_ntfs_usn.sh
- [ ] Source : scalpel.ntfs.usn (+ usnjls).
- [ ] Historique des modifications du volume (création/suppression/renommage).
- [ ] Preuve d'activité : rapport PDF tabulaire chronologique.

--- 2.7. Raccourcis .lnk — vigil_lnk.sh
- [ ] Sources : lnkfiles + lnkinfo.
- [ ] Prouvent l'existence de fichiers/dossiers même supprimés : rapport
    ciblé très probant (chemin cible, dates, volume, n° de série).

--- 2.8. Thumbs.db / thumbcache — vigil_thumbs.sh
- [ ] Source : thumbs.
- [ ] Preuve d'existence d'images supprimées : extraire les vignettes,
    rapport PDF avec vignettes incluses + option --copy-to vers /stockage.

--- 2.9. Exécutables PE — vigil_pe.sh
- [ ] Sources : pefiles + pecheck.
- [ ] Métadonnées des .exe (compagnie, version, checksum, import/export) :
    identification logiciels, détection d'exécutables suspects.

--- 2.10. Clé produit Windows / BOOTSTAT — vigil_productkey.sh
- [ ] Sources : scalpel.productkey + bootstat.
- [ ] Clé produit Windows (MSDM ACPI), BOOTSTAT.DAT : identification de la
    machine, arrêts/démarrages anormaux.


### AXE 3 — MODULES FORENSIQUES PRIORITÉ 2


--- 3.1. Multi-hash + vérification ISO Windows — vigil_hashes.sh
- [ ] Sources : hashs + sha4db + hashwiniso.
- [ ] xxh64/md5/sha1/sha256 en parallèle pour croiser les bases externes
    (NSRL-like fournies par les autorités, cf. checksafe).

--- 3.2. Navigateurs / credentials — vigil_browsers.sh
- [ ] Sources : scalpel.browser.chromium / scalpel.browser.edge / ffpwd /
    scalpel.activities.cacheparser.
- [ ] SENSIBLE : activation explicite par l'opérateur, cadré dans la custody
    (log_action dédié « extraction credentials »).
- [ ] Historique, téléchargements, cookies/caches ; credentials Firefox
    (ffpwd) et Chromium/Edge (login data SQLite).

--- 3.3. Bases de données — vigil_databases.sh
- [ ] Source : databases (export sqlite .dump.sql + esedbexport).
- [ ] Détection des fichiers SQLite / ESEDB présents + export lisible.

--- 3.4. Détection d'encodage — vigil_encoding.sh
- [ ] Sources : detect / 2utf8.
- [ ] Identifier les fichiers non-UTF8, proposer conversion vers /stockage
    (--copy-to), jamais sur le support.

--- 3.5. Indexation plein texte — vigil_index.sh (à évaluer)
- [ ] Sources : wordset + wordget, xapian/omega + quest.
- [ ] Dépendances lourdes (xapian/omega) : évaluer l'apport vs coût avant
    d'implémenter.


### AXE 4 — RÉCUPÉRATION DE FICHIERS SUPPRIMÉS (carving — action ÉCRITURE)


Action DISTINCTE des scans lecture seule : jamais dans vigil_scan_all.sh.
Écrit TOUJOURS dans /stockage ou un dossier choisi via la GUI, jamais dans
/investigation.

--- 4.1. Identification des fichiers supprimés
- [ ] Sources : MFT (AXE 2.5) + USN (AXE 2.6) pour identifier CE qui a
    été supprimé avant toute récupération (rapport ciblé).
- [ ] gforemost / gphotorec : carving sur le support monté RO (lecture des
    blocs libres ; écriture des fichiers récupérés vers la destination).

--- 4.2. Récupération guidée
- [ ] Sources : gforemost / gphotorec / ntfsundel.
- [ ] Destination du dossier de récupération choisie via la GUI
    (filedialog, défaut /stockage/<projet>/recuperation/).
- [ ] Jamais de réécriture sur le support : vérifier que la destination est
    hors /investigation avant de lancer (fail si dedans).
- [ ] Custody renforcée : log_action par fichier récupéré (source approx,
    chemin de destination, SHA-256 du fichier récupéré).
- [ ] Rapport PDF : liste des fichiers récupérés + stats par type + hash
    SHA-256 (le dossier de récupération devient un livrable forensique).


### AXE 5 — MODULES SPÉCIFIQUES / NICHE (activation explicite)


--- 5.1. Xbox 360 — vigil_xbox360.sh
- [ ] Sources : isXbx306Hd / mount.xtaf / xbox360.
- [ ] Le filtre Xbox 360 existe déjà en GUI mais le montage XTAF n'est PAS
    implémenté : monter un disque Xbox 360 (XTAF) en lecture seule et
    extraire les fichiers intéressants en un seul script.
- [ ] Tag device xbox360 dans la GUI (preset AXE 1.2).

--- 5.2. Mode « Smartphone » (MTP/Android) — logique à définir
- [ ] Sources : scan / mtp / jmtpfs / adbackup / adbscan.
- [ ] ATTENTION : MTP fait des allers-retours (pas de lecture seule fiable)
    -> mode « acquisition » : copie intégrale vers /stockage PUIS analyse
    de la copie (jamais d'analyse live du téléphone).
- [ ] Protection d'écriture maximale : montage en lecture seule quand le
    protocole le permet, refuser sinon (explain à l'opérateur).
- [ ] Android : adbackup + adbscan couplés à la branche MTP (adb).

--- 5.3. Capture de session (option de custody visuelle)
- [ ] Sources : snapshot (écran) + record (vidéo ffmpeg).
- [ ] Renforce la chaîne de custody visuelle : activation explicite par
    l'opérateur depuis la GUI.


### AXE 6 — DÉPENDANCES & POST-INSTALL (à tenir à jour À CHAQUE module livré)
- [ ] scripts/post-install/requirements.txt : ajouter les outils requis par
    chaque nouveau module au fur et à mesure (sleuthkit déjà présent pour
    MFT/USN ; duff pour dédoublonnage ; ewfimager déjà couvert par
    ewf-tools ; etc.). Vérifier : pspg, pv, xxd/xxh64sum, evtx2tsv,
    esedbexport (libesedb), jmtpfs (déjà), libewf, reglookup.
- [ ] scripts/post-install/post_install_vigil.sh : intégrer l'installation
    des nouveaux outils + copie des nouveaux scripts dans /opt/vigil/scripts/.
- [ ] Vérifier la disponibilité des binaires embarqués de scalpel (regdump,
    lnkinfo, pecheck, eseparser, q, scalpel.usb*, mftdump, usnjls, etc.) —
    prévoir installation via paquet ou réimplémentation légère si non
    packagés.
- [ ] À CHAQUE module livré (AXE 2/3/4/5) : mettre à jour requirements.txt +
    post_install + le tester sur installation fraîche.


### ORDRE DE TRAVAIL SUGGÉRÉ


0. AXE 0 (décisions en suspens « recherche de menaces ») — PRIORITÉ
   MAXIMALE : à trancher juste après la validation des tests phase 4.
1. AXE 1 (presets + normalisation des noms) — à faire EN PREMIER pour que
   les modules suivants héritent du bon nommage et des bons presets.
2. AXE 2 (modules priorité 1 : registre → USB → timeline → evtx → MFT →
   USN → lnk → thumbs → PE → productkey) — valeur probatoire immédiate.
3. AXE 4.1 (identification des supprimés via MFT/USN déjà livrés en AXE 2)
   puis AXE 4.2 (carving guidé) — s'appuie sur 2.5/2.6.
4. AXE 3 (priorité 2 : hashes, navigateurs, bases de données, encodage).
5. AXE 5 (niche : Xbox, smartphone, capture) — selon besoin.
6. AXE 6 en continu : post-install mis à jour à chaque module livré.

================================================================================



---

## Annexe 2 — todo_tests.txt

Import de la liste existante sur `main`, blob `0f48481b1ab6d54baa9f48c909da998e78a498cf`. [Source historique](https://github.com/Gvte-Kali/vigil/blob/main/todo_tests.txt). Statuts d'origine conservés ; les éléments ouverts historiques restent à arbitrer selon les phases actives ci-dessus.


### VIGIL — TESTS À PASSER AVANT DE PASSER À L'ÉTAPE SUIVANTE


Un axe / une étape du todo.txt n'est cochée [x] que si TOUS ses tests
passent. Chaque livraison ajoute ses tests ici, groupés par étape du todo.

Légende : [ ] à passer / [x] passé. Environnement de test : PC de dev
(Parrot OS, /opt/vigil), support USB de test monté RO dans /investigation,
avec projet + utilisateur actifs.


### TESTS TRANSVERSES (à repasser à chaque livraison qui touche la GUI ou un script référencé par l'orchestrateur)
- [ ] `bash -n <script.sh>` sur chaque script modifié (syntaxe).
- [ ] `python3 -m py_compile gui/<module>.py` sur chaque module Python modifié.
- [ ] GUI : ouvrir la page d'analyse, aucune erreur dans la console au
    démarrage, au changement de filtre, au changement de script.
- [ ] Lancer un scan quelconque depuis la GUI (konsole s'ouvre, custody
    journalisée, PDF généré, copie dans le dossier du projet).
- [ ] `vigil_scan_all.sh` : s'exécute de bout en bout sans référence cassée
    (aucun « Script introuvable »), PDF consolidé généré.
- [ ] Scan antivirus depuis la page d'accueil : fonctionne toujours
    (montage → scan → démontage).


### ÉTAPE 1.1 — FILTRES PÉRIPHÉRIQUE (Windows / XBOX 360)


Tests manuels GUI (page « Analyse du périphérique USB ») :
- [x] Filtre « Tout afficher » : tous les scripts visibles (génériques +
    taggés), rien n'a changé par rapport à avant.
- [x] Filtre « Générique » : uniquement les scripts sans tag périphérique.
- [x] Filtre « Windows » : scripts GÉNÉRIQUES + scripts taggés windows —
    les scripts génériques (recensement, images, vidéos, audio,
    bureautique, archives, crypto, entropie, bigfiles) DOIVENT apparaître
    (c'était le bug : ils disparaissaient).
- [x] Filtre « XBOX 360 » : génériques + taggés xbox360 (aucun script taggé
    xbox360 aujourd'hui — ne doit PAS être vide pour autant grâce aux
    génériques).
- [x] La section « Lancer plusieurs scans » suit le même filtre que le menu
    déroulant individuel (mêmes scripts affichés dans les deux endroits).
- [x] Changer de filtre conserve l'état coché/décoché des scripts multi-scan
    déjà vus (l'état du tableau persiste entre les changements de filtre).
- [x] Sélection d'un script sous un filtre, changement de filtre : le script
    sélectionné se réinitialise proprement s'il n'est plus visible (retour
    au premier script visible, paramètres reconstruits).
- [x] Filtre « Windows » + « Lancer les analyses sélectionnées » : lance
    uniquement les scripts visibles ET cochés (pas les scripts cachés par
    le filtre).

Tests automatiques (journaliers, sans GUI) :
- [x] `python3 -c` sur la fonction de filtrage avec un SCRIPTS factice :
    windows → contient un script générique ET un script taggé windows ;
    xbox360 → contient le générique ; all → tout ; generic → sans tag
    uniquement. (fonction pure, testable hors Tk.)


### ÉTAPE 1.2 — PRESETS PERSONNALISÉS


Tests automatiques (données, sans Tk — PASSÉS au commit de l'étape 1.2) :
- [x] system_presets() : Windows/XBOX = génériques + taggés, clés "system:"
    (testé avec catalogue factice).
- [x] load_presets() : fichier absent -> {} ; JSON corrompu -> {} sans crash ;
    structure non-dict -> {} ; entrée "system:*" injectée -> ignorée.
- [x] create_preset() : nom vide et préfixe "system:" refusés ; chemins
    dédoublonnés/triés ; persistance disque vérifiée (presets.json).
- [x] delete_preset() : preset système refusé ; personnalisé supprimé ;
    suppression double -> refus propre.

Stockage / données (GUI) :
- [x] Sans presets.json : la GUI démarre sans erreur, menu presets vide ou
    presets système uniquement.
- [x] presets.json corrompu (JSON invalide) : la GUI démarre sans crash,
    message d'avertissement, presets système toujours disponibles.
- [x] presets.json contenant un preset référençant un script supprimé :
    sélection du preset → le script inconnu est ignoré avec avertissement,
    pas de crash.
- [x] Presets système (« Windows », « XBOX 360 ») : non modifiables, non
    supprimables (bouton supprimer refusé avec message).

Création / édition (via la fenêtre « Gérer les presets… », voir 1.4) :
- [x] Création d'un preset sans nom → erreur claire.
- [x] Création avec un nom déjà pris par un preset système → refusé avec
    message.
- [x] Créer un preset avec les analyses cochées dans la fenêtre dédiée →
    sauvegardé dans data/presets.json, visible après redémarrage de la GUI.
- [x] État coché des scripts sauvegardé/restauré : cocher 3 analyses, créer
    le preset, tout décocher, appliquer le preset → les 3 analyses
    reviennent cochées et les autres non.
- [x] Supprimer un preset personnalisé → retiré de presets.json, plus dans le
    menu après redémarrage.

Exécution :
- [x] Appliquer un preset depuis la fenêtre « Gérer les presets » : le
    tableau principal bascule sur « Tout afficher » et coche EXACTEMENT
    les analyses du preset (les autres décochées).
- [x] « Lancer les analyses sélectionnées » après application d'un preset :
    seuls les scripts du preset sont exécutés (vérifier dans konsole et
    dans chain_of_custody.log — détail « preset=<nom> »).
- [x] Décocher une ligne à la main après application d'un preset : le nom
    du preset n'est plus journalisé dans la custody (sélection modifiée).
- [x] Custody : chaque lancement de preset journalise l'action
    (lancement_multi_scans avec le nom du preset dans le détail).
- [x] PDF consolidé généré pour les scripts du preset uniquement.


### ÉTAPE 1.4 — TABLEAU DES SCANS + FENÊTRE PRESETS (refonte ergonomique)


Tableau principal (section « Lancer plusieurs scans ») :
- [x] Le tableau affiche une ligne par analyse visible sous le filtre
    courant, colonnes « ✓ / Analyse / Périphérique ».
- [x] Clic sur une ligne : bascule la coche (✔ apparaît/disparaît) ;
    plusieurs clics rapides fiables, pas de décalage de ligne (les lignes
    ont une hauteur fixe).
- [x] « Tout cocher » / « Tout décocher » : n'affectent que les lignes
    visibles sous le filtre courant ; l'état des lignes filtrées est
    conservé.
- [x] Défilement du tableau correct quand le nombre de scripts dépasse
    la hauteur visible (les prochains modules de l'AXE 2 vont l'agrandir).
- [x] L'état coché/décoché persiste entre changements de filtre.

Paramètres des analyses cochées (panneau sous le tableau) :
- [x] Cocher des analyses : le panneau « Paramètres des analyses cochées »
    se reconstruit et liste les paramètres des seules analyses cochées.
- [x] Tout décocher : le panneau se vide (aucune ligne).
- [x] Paramètre partagé (même libellé, ex : une option commune à plusieurs
    analyses) : une seule ligne, suffixe « (N analyses) » — la coche
    s'applique à toutes les analyses concernées.
- [x] Paramètre de type dossier : case + champ + bouton Parcourir ; le
    dossier choisi est bien passé au script concerné (vérifier dans le
    konsole : --copy-to <dossier>).
- [x] L'option « Générer un rapport PDF » n'apparaît PAS dans le panneau
    (le multi-scans génère déjà le PDF consolidé).
- [x] Décocher une analyse : ses paramètres disparaissent du panneau, les
    valeurs saisies des autres lignes sont conservées.
- [x] Lancement : chaque argument coché est bien passé à son script (pas
    d'argument d'une analyse non cochée).

Menu déroulant « Preset » (page d'analyse, au-dessus du tableau) :
- [x] Le menu déroulant liste les presets système + personnalisés.
- [x] Sélection d'un preset + « Appliquer » : le tableau bascule sur
    « Tout afficher » et coche exactement les analyses du preset, sans
    ouvrir de fenêtre.
- [x] Après création/suppression dans la fenêtre de gestion, le menu
    déroulant est mis à jour (nouveau preset listé / disparu).
- [x] Aucun preset disponible : « Appliquer » affiche un avertissement
    clair, pas de crash.

Fenêtre « Gérer les presets… » (créer / modifier / supprimer uniquement) :
- [x] Ouverture depuis le bouton « Gérer… » ; fenêtre modale.
- [x] La fenêtre s'ouvre ENTIEREMENT visible à l'écran, sans
    redimensionnement nécessaire (quel que soit l'écran).
- [x] Molette de la souris : fait défiler tout le contenu de la fenêtre
    (présélectionné : survol des cadres/labels/champs). Les deux Treeview
    (presets existants, création) gardent leur défilement interne quand
    le pointeur est dessus.
- [x] Barre de défilement verticale visible à droite de la fenêtre,
    fonctionnelle au glisser-déposer.
- [x] Tableau des presets existants : nom, type (Système/Personnalisé),
    nombre d'analyses.
- [ ] Barre de défilement verticale à droite de la liste des presets
    existants : visible et fonctionnelle (molette + glisser-déposer)
    quand le nombre de presets dépasse la hauteur du tableau.
- [x] Sélection d'un preset dans le tableau : charge automatiquement son
    nom et ses analyses dans le formulaire du bas (prêt à modifier).
- [x] Supprimer un preset système : refusé avec message.
- [x] Supprimer un preset personnalisé : retiré de presets.json, plus
    listé après réouverture de la fenêtre, et disparu du menu déroulant.
- [x] Modification : charger un preset, décocher/cocher des analyses,
    « Enregistrer » → confirmation de remplacement, preset mis à jour
    dans presets.json et dans le menu déroulant de la page d'analyse.
- [x] Édition d'un preset système : chargé dans le formulaire, mais
    l'enregistrement sous le même nom est refusé (choisir un autre nom
    crée une variante).
- [x] Création : le tableau du bas liste TOUTES les analyses (tous
    filtres confondus) ; clic pour cocher.
- [x] Création sans nom / sans aucune analyse cochée / nom préfixé
    « system: » / nom d'un preset système : refusés avec message clair.
- [x] « Vider le formulaire » : décoche tout, efface le nom, désélectionne.
- [x] Preset enregistré : visible dans le tableau des presets existants
    (sélectionné) et dans data/presets.json.

Fenêtres (toutes) :
- [x] Chaque fenêtre/assistant de l'application (page d'analyse, presets,
    projets, utilisateurs, stockage, imagerie, ClamAV, accueil) s'ouvre
    ENTIEREMENT dans l'écran, sans redimensionnement nécessaire.
- [x] Molette de la souris sur la page d'analyse : fait défiler TOUTE la
    page (barre de défilement de la page), y compris quand le pointeur
    survole des widgets enfants (labels, cadres, champs, boutons) — le
    défilement ne doit plus se couper au survol d'un widget.
- [x] Molette au-dessus du tableau multi-scans (Treeview) : le tableau
    garde son propre défilement interne (pas de double défilement de la
    page en arrière-plan).
- [x] Molette sur la fenêtre « Gérer les presets » : elle continue de
    défiler normalement (le nouveau bind de la page d'analyse ne doit
    pas interférer avec les fenêtres séparées).
- [x] Défilement de la page d'analyse par la barre verticale
    (glisser-déposer) : toujours fonctionnel.
- [x] Le tableau multi-scans n'est pas plus large que la fenêtre (colonnes
    ✓/Analyse/Périphérique resserrées).

Rapport de recensement (vigil_census.sh + vigil_pdf.py kind=census) :
- [x] Section « Fichiers par dossier » présente dans le PDF : tableau
    reprenant toute l'arborescence, uniquement les dossiers, avec le
    nombre de fichiers de chaque dossier (comptage direct, pas
    récursif).
- [x] Chaque dossier est affiché avec son CHEMIN COMPLET (arborescence
    dans le nom, ex : sdb1/d1/d2) et la liste est classée par ordre
    alphabétique.

Rapport bureautique (vigil_office.sh + vigil_pdf.py kind=office) :
- [x] Le tableau « Liste des fichiers bureautiques » affiche l'EXTENSION
    (docx, odt, xlsx, pptx...) dans la dernière colonne, et non plus le
    type MIME.
- [x] La colonne Extension est assez large pour que l'extension tienne
    sur UNE seule ligne (pas de retour à la ligne).
- [x] Fichiers cachés comptés : un fichier .hiddenfile à la racine et
    un fichier dans .hiddendir apparaissent dans les comptages
    (find -type f ne filtre pas les fichiers point).
- [x] Ligne Total = nombre total de fichiers recensés.
- [x] Doublons : section « Doublons (résumé) » concise — groupes,
    fichiers impliqués, copies redondantes, volume redondant — et
    PLUS aucune énumération de groupes/emplacements (sur un gros
    disque, le rapport ne doit pas exploser en pages).
- [x] Le détail des doublons reste consultable dans la base SQLite et
    l'export TSV du dossier du projet.


### ÉTAPE 1.3 — NORMALISATION DES NOMS DE SCRIPTS


Convention : vigil_<catégorie>_<action>.sh.
- [x] Renommage effectif dans le dépôt (git mv) :
    mount_usb_ro.sh       → vigil_usb_mount.sh (scripts/analyse/)
    umount_usb_ro.sh      → vigil_usb_umount.sh (scripts/analyse/)
    mount_stockage.sh     → vigil_stockage_mount.sh (scripts/stockage/)
    umount_stockage.sh    → vigil_stockage_umount.sh (scripts/stockage/)
    vigil_images_analysis.sh → vigil_images.sh
    vigil_videos_analysis.sh  → vigil_videos.sh
    vigil_audio_analysis.sh   → vigil_audio.sh
    vigil_office_analysis.sh  → vigil_office.sh
    vigil_archives_analysis.sh→ vigil_archives.sh
    vigil_crypto_analysis.sh  → vigil_crypto.sh
    vigil_entropy_analysis.sh → vigil_entropy.sh
    vigil_bigfiles_analysis.sh→ vigil_bigfiles.sh
    (vigil_census.sh, vigil_clamav_*.sh, vigil_disk_imager.sh,
    vigil_disk_clone.sh, vigil_export_project.sh déjà conformes)
- [x] `grep -rn "mount_usb_ro\|umount_usb_ro\|_analysis\.sh"` ne retourne
    plus AUCUNE référence aux anciens noms dans tout le dépôt (scripts,
    GUI, docs, post-install, Vigil-CLI).
    (vérifié le 2026-09-21 : aucune occurrence hors todo_tests.txt ;
    les libellés custody post_mount_analysis de Vigil-CLI sont des
    étiquettes d'action, pas des chemins)
- [x] Docstring « Usage : » de chaque script renommé mise à jour avec le
    nouveau nom.
    (aucun des 12 scripts renommés n'a de ligne Usage statique ; les
    usages affichés utilisent $0 — rien à corriger)
- [x] vigil_scan_all.sh : chemins mis à jour, `bash -n` OK (exécution
    complète = test transverse ci-dessus, à passer sur le PC de dev).
- [x] GUI : chaque script se lance depuis la page d'analyse (bouton Lancer
    individuel) avec le nouveau nom.
- [x] Multi-scan + PDF consolidé : le mapping _SCRIPT_KIND (et le JSON de
    chaque script) est cohérent avec les nouveaux noms.
- [x] Scan antivirus (page d'accueil, vigil_clamav_full_scan.sh) : montage
    et démontage utilisent les nouveaux noms — test complet OK.
- [x] Page stockage (vigil_stockage_gui.py) : monter/démonter fonctionnent
    avec les nouveaux noms.
- [x] Imagerie (vigil_imager_gui.py + vigil_disk_imager.sh /
    vigil_disk_clone.sh) : non renommés, aucune référence aux anciens
    noms (vérifié par grep).
- [x] Docs : chaque .md référençant un ancien nom mis à jour
    (montage-lecture-seule.md, demontage.md, orchestrateur.md, README...).
- [x] Syntaxe auto : `bash -n` sur les 12 scripts renommés + scan_all +
    clamav_full_scan + faces_detection + stockage, et
    `python3 -m py_compile` sur les 2 GUI : OK.
- [x] Catalogue GUI : tous les chemins de SCRIPTS existent sur disque
    (test auto rejoué avec les nouveaux noms).
- [x] Post-install : si post_install_vigil.sh copie/référence les scripts,
    chemins mis à jour ; installation fraîche testée (AXE 6).
    (grep OK : post_install_vigil.sh ne référence aucun ancien nom ;
    l'installation fraîche reste à tester)
- [x] Installation de prod (/opt/vigil) : après git pull, ancien et nouveau
    nom coexistent (l'ancien n'est pas supprimé par git pull) → vérifier
    qu'aucun fichier orphelin .sh ancien nommé n'est encore appelé
    (le post-install ou un script de migration doit nettoyer).


### SÉLECTION UTILISATEUR AU MONTAGE (stockage uniquement — analyse : GUI) : [ ] vigil_usb_mount.sh ne demande PAS l'utilisateur (pré-sélection GUI, data/active_user) — aucun prompt utilisateur au démarrage. [ ] vigil_stockage_mount.sh affiche « === Utilisateur === » avec la liste des profils GUI + « [q] Quitter », sans jamais montrer (no-user). [ ] Choix valide : data/active_user mis à jour, custody journalisée sous l'utilisateur choisi. [ ] Choix invalide : « ✗ Choix invalide », redemande (pas de sortie). [ ] 'q' : sortie propre immédiate du script. [ ] Aucun utilisateur configuré : « ❌ Aucun utilisateur configuré » + indication GUI, sortie du script. [ ] « q » dispo aussi aux prompts de démontage/relance (o/n, q pour quitter) dans les deux scripts de montage. TRIAGE USB ANTI-RUBBER DUCKY (intégré à vigil_usb_mount.sh) — 2.0

Procédure guidée :
- [ ] Lancement de vigil_usb_mount.sh : après le nettoyage initial, la
    console demande de DÉBRANCHER les périphériques USB et attend une
    validation par Entrée.
- [ ] Après la validation : « Baseline USB enregistrée : N périphérique(s)
    présents » s'affiche (les périphériques internes — hubs racines,
    contrôleurs — restent présents, c'est normal).
- [ ] La console demande ensuite de BRANCHER les périphériques à analyser
    et attend une validation par Entrée.
- [ ] Après la validation : attente de 10 s avec barre de progression
    [##########] (une case par seconde) puis « N périphérique(s) USB
    détecté(s) au total ».
- [ ] Des Entrées tapées PENDANT le décompte 10 s sont purgées (tampon
    clavier vidé à chaque seconde) : elles ne sont jamais réutilisées
    comme réponse au prompt suivant (bug des doubles Entrées).
- [ ] Clear + bannière ASCII après le décompte avant l'affichage des
    périphériques détectés.
Rapport PDF :
- [ ] Un rapport PDF de triage (rapport_usbhid_*) est généré à CHAQUE
    montage dans /opt/vigil/rapports, même sans clavier détecté (trace
    de procédure), et copié dans le dossier du projet.
- [ ] Le PDF contient : comptages baseline/après/nouveaux/HID, le tableau
    des périphériques apparus (fabricant, produit, VID:PID, n° série,
    interface clavier OUI/Non) et la section « Procédure de triage ».
Protection du clavier/souris de travail (CRITIQUE) :
- [ ] Clavier/souris restés branchés pendant la baseline : ils apparaissent
    dans la baseline, puis ne sont JAMAIS proposés au blocage — aucune
    frappe n'est bloquée, ils restent fonctionnels pendant tout le triage.
- [ ] Clavier/souris débranchés pendant la baseline puis rebranchés :
    BLOCAGE AUTOMATIQUE par défaut (pas de question interactive) —
    l'alerte rouge encadrée « PÉRIPHÉRIQUE SUSPECT DÉTECTÉ » s'affiche
    et les frappes sont bloquées sans confirmation.
- [ ] Pour garder fonctionnel un clavier/souris de travail débranché/
    rebranché : l'ajouter à la whitelist via la GUI
    (Accueil > Configuration > Périphériques USB), relancer le montage
    → « Clavier HID whitelisté — frappes actives (whitelist) », le
    clavier reste utilisable immédiatement.
- [ ] Un clavier de test suspect (ex. BadKB) NON whitelisté : frappes
    bloquées automatiquement, le clavier de travail reste fonctionnel.
- [ ] Écran suivant : clear + ASCII art — bannière ROUGE avec résumé
    « N périphérique(s) suspect(s) détecté(s) » si blocage, bannière
    VERTE « périphérique(s) protégé(s) » si whitelist(s), bannière
    bleue « aucun périphérique suspect » sinon.
- [ ] Liste des périphériques : section rouge « PÉRIPHÉRIQUE(S)
    SUSPECT(S) — interdits de montage » (vocabulaire simple, pas de
    « HID » ni « Rubber Ducky » dans l'affichage).
- [ ] Rapport PDF : ligne « Protégés par l'utilisateur (frappes actives) »
    + ligne « Périphériques blacklistés bloqués » + colonne « Statut »
    (Blacklisté — bloqué / protégé / bloqué / stockage) + paragraphe
    explicatif si protected_count > 0.
- [ ] Custody : les protections sont journalisées (usb_triage_hid,
    statut warning, « protégé par l'utilisateur »).

Détection Rubber Ducky (si périphérique HID de test disponible) :
- [ ] Un périphérique avec interface clavier détecté entre les deux scans
    provoque l'alerte rouge « Clavier HID détecté » (fabricant, produit,
    VID:PID) dans la console.
- [ ] Les frappes du périphérique sont bloquées (unbind usbhid) : taper
    sur ce clavier n'envoie RIEN au poste d'analyse.
- [ ] Le périphérique HID apparaît dans la liste des périphériques en
    section dédiée « NON MONTABLE(S) » avec ses descripteurs.
- [ ] Le rapport PDF contient l'alerte ALERTE en rouge et la ligne du
    périphérique sur fond rouge.
- [ ] Aucun périphérique HID n'est proposé au montage (pas de numéro
    associé, pas de montage possible).
Touche « r » (écran de sélection) :
- [ ] « r » à l'écran « Entrez le numéro du périphérique » rafraîchit la
    liste lsblk et réaffiche toute la liste (montables + HID non
    montables) sans quitter le script.
- [ ] Périphérique branché lentement (non vu au premier affichage) :
    brancher, « r », il apparaît — pas besoin de relancer le script.
- [ ] « r » sans aucun périphérique : message d'erreur clair, on peut
    réessayer après branchement.
- [ ] « q » quitte toujours proprement (custody journalisée).
Option « q » et fin automatique (ducky seul) :
- [ ] Écran « Sélection du type de périphérique » : l'option [q] Quitter est
    affichée ; « q » ou « Q » quitte proprement (custody journalisée,
    final_pause, code 0).
- [ ] Choix invalide (ex. 4) : message d'erreur inchangé.
- [ ] Scénario ducky seul : ne brancher QUE le clavier suspect au triage,
    choisir [2] → le rapport PDF de triage est généré puis le script
    AFFICHE « Le seul périphérique détecté est un clavier suspect
    (bloqué) » et se termine proprement — pas d'écran de sélection de
    type ni de liste de montage.
- [ ] Scénario ducky + clé stockage : les deux branchés, ducky bloqué →
    le script CONTINUE normalement vers la sélection du type et la clé
    reste montable.
- [ ] Scénario ducky + clé restée branchée à la baseline (whitelistée) :
    le script CONTINUE (la clé whiteliste ne déclenche pas la fin).
- [ ] Custody : « usb_triage_end » journalisé en statut alert lors de la
    fin automatique.

Non-régression montage :
- [ ] Le montage normal (clé USB sans HID) fonctionne de bout en bout
    comme avant : détection, sélection, blockdev --setro, montage RO,
    hash SHA-256.
- [ ] Mode smartphone (MTP) et CD-ROM : non affectés par le triage.

TRIAGE USB STOCKAGE (vigil_stockage_mount.sh) — même procédure que 2.0 :
- [ ] Le triage démarre automatiquement après le nettoyage des montages
    /stockage existants (avant la recherche des périphériques).
- [ ] Baseline → branchement → barre 10 s : un ducky branché pendant la
    fenêtre de branchement est détecté et bloqué (frappes coupées).
- [ ] Le clavier/souris de travail (restés branchés à la baseline) ne sont
    jamais bloqués.
- [ ] Clé de stockage seule : le triage passe (« Aucun clavier HID
    détecté ») et la sélection/montage se fait normalement.
- [ ] Rapport PDF de triage généré (rapport_usbhid_*, nouveau format
    rapport_usbhid_jj-mm-aaaa_hh"h"mm"m"ss"s.pdf).
- [ ] Seul périphérique = ducky bloqué ou blacklisté : fin propre du
    script après le PDF (« Le seul périphérique détecté... »),
    custody usb_triage_end_stockage journalisée.
- [ ] Périphérique blacklisté (authorized=0) présent dès le départ : le
    retry « Réparation des périphériques USB bloqués » ne le ré-autorise
    PAS (il reste invisible dans lsblk).
- [ ] La liste des périphériques HID bloqués apparaît en rouge dans la
    section « Périphériques disponibles » (interdits de montage).

GUI PÉRIPHÉRIQUES USB (Accueil > Configuration > Périphériques USB) :
- [ ] La fenêtre s'ouvre depuis l'accueil (bouton « Périphériques USB »
    de la section Configuration) sans redimensionnement manuel, taille
    par défaut suffisante.
- [ ] Inventaire : les périphériques USB connectés apparaissent (port,
    fabricant/produit, VID:PID, n° de série, colonne Clavier OUI/non,
    statut : Whitelisté / Blacklisté / Non listé).
- [ ] Bouton « Rafraîîchir » : re-liste les périphériques (brancher une
    clé puis rafraîchir → elle apparaît).
- [ ] Sélection d'un périphérique + « Whitelister (confiance) » : entrée
    VID:PID (et n° de série si présent) ajoutée à data/usb/whitelist.txt,
    statut mis à jour dans le tableau.
- [ ] Sélection + « Blacklister (suspect) » (confirmation demandée) :
    entrées ajoutées à data/usb/blacklist.txt, statut Blacklisté.
- [ ] Tableaux whitelist/blacklist : « Ajouter » (invite VID:PID ou n° de
    série) et « Retirer » (suppression de l'entrée sélectionnée)
    mettent à jour les tableaux ; « Enregistrer les listes » persiste
    les deux fichiers (data/usb/whitelist.txt, data/usb/blacklist.txt,
    une entrée par ligne).
- [ ] La liste des périphériques s'affiche DÈS le premier affichage après
    le choix du mode (sans taper « r ») — « ✅ N périphérique(s)
    détecté(s) » puis le tableau des périphériques disponibles.
- [ ] Effet au montage suivant : un périphérique blacklisté (même clé
    stockage non-HID) est bloqué d'office (authorized=0, non visible
    dans lsblk), message rouge « Périphérique blacklisté bloqué »,
    ligne « Blacklisté — bloqué » dans le PDF de triage.
- [ ] Effet au montage suivant : un clavier whitelisté débranché puis
    rebranché n'est PAS bloqué (« Clavier HID whitelisté », frappes
    actives).
- [ ] Cas « seul périphérique = blacklisté » : le script se termine
    proprement après le PDF de triage (« Le seul périphérique détecté
    est BLACKLISTÉ (bloqué) »), custody usb_triage_end journalisée.
- [ ] Retirer le périphérique des listes via la GUI le rend à nouveau
    analysable au montage suivant.
- [ ] Icône USB : la fenêtre affiche l'icône Lucide `usb` (fichier
    data/icons/usb.svg) sur le bouton d'accueil et les sections — pas
    seulement le symbole Unicode de repli.
- [ ] Lancement de la GUI USB : la fenêtre s'ouvre SANS erreur silencieuse ;
    en cas de crash d'une fenêtre enfant, la traceback est journalisée
    dans data/gui_child.log (plus de DEVNULL silencieux).


### RECENSEMENT — UN SEUL JEU DE LIVRABLES PAR PROJET (purge avant écriture)
- [ ] Premier recensement sur un projet : livrables créés dans le dossier du
    projet (census_<horodatage>.sqlite/.tsv/.sqlite.sha256, .sains.*,
    .doublons.*, copie rapport_census_*.pdf).
- [ ] Second recensement (même projet, après remontage ou relance) : le
    message « Nettoyage de N fichier(s) de recensement précédent(s) »
    s'affiche, les anciens census_*.sqlite/.tsv/.sha256, .sains.*,
    .doublons.* et rapport_census_*.pdf du projet sont supprimés, les
    nouveaux les remplacent — il ne reste QU'UN seul jeu de fichiers de
    recensement, quel que soit le nombre d'exécutions.
- [ ] Les autres livrables du projet (rapports des autres analyses PDF,
    chain_of_custody.log, export projet, vigil_census.json) ne sont PAS
    touchés par la purge.
- [ ] La purge ne s'applique qu'au projet ACTIF : les recensements des
    autres projets restent intacts.
- [ ] Mode --no-project (chasse) : l'index SQLite + TSV + signature sont
    écrits dans hunt/ (à la racine du projet), la purge supprime les
    census_* de hunt/ avant réécriture, aucun événement de chaîne de
    custody n'est tracé, le dossier du projet actif n'est PAS touché.
- [ ] Les fichiers signalés .sha256 du recensement courant correspondent
    bien à la nouvelle base (hash recalculé après réécriture).


### ÉTAPE 2.x — MODULES FORENSIQUES (à compléter à chaque module livré)


Patron commun (pour CHAQUE nouveau module vigil_<module>.sh) :
- [ ] `bash -n` + lancement avec `--help`/usage sans erreur.
- [ ] Sans support monté : message clair, pas de crash.
- [ ] Support de test monté RO : exécution complète, rapport PDF généré,
    copie dans le dossier du projet.
- [ ] Custody : événements start/success (ou error) dans chain_of_custody.log
    avec le format unifié (User/Entity/Project/Action/Status/Message).
- [ ] Lecture seule : aucun fichier écrit dans /investigation (vérifier
    avant/après : `find /investigation -newer <marqueur>` ne rien donner).
- [ ] Entrée GUI : le script apparaît dans la page d'analyse avec ses
    paramètres, se lance, le filtre périphérique adéquat l'affiche
    (générique ou taggé windows).
- [ ] Orchestrateur : ajouté à vigil_scan_all.sh (lecture seule uniquement)
    et le PDF consolidé l'inclut.
- [ ] Doc : docs/analyse-forensique/<module>.md + entrée README de catégorie.

Module par module (à cocher avec le nom du module une fois livré) :
- [ ] vigil_registry.sh (2.3)
- [ ] vigil_usb_history.sh (2.1)
- [ ] vigil_timeline.sh (2.2)
- [ ] vigil_evtx.sh (2.4)
- [ ] vigil_ntfs_mft.sh (2.5)
- [ ] vigil_ntfs_usn.sh (2.6)
- [ ] vigil_lnk.sh (2.7)
- [ ] vigil_thumbs.sh (2.8)
- [ ] vigil_pe.sh (2.9)
- [ ] vigil_productkey.sh (2.10)


### ÉTAPES 3.x / 4.x / 5.x — à compléter quand livrées (même patron que 2.x)
- [ ] (réservé)


### 

PHASE 4 — RECHERCHE DE MENACES (extensions trompeuses + audit ciblé + PDF
consolidé unique)
================================================================================
ÉTAPE 4.1 — CENSUS : AUDIT EXTENSION/MIME
--------------------------------------------------------------------------------
- [ ] `bash -n scripts/analyse/vigil_census.sh` passe.
- [ ] Recensement d'une clé de test avec un fichier `photo.jpg` renommé depuis
    un exécutable (copier /bin/ls vers photo.jpg sur la clé) :
    - la sortie affiche « Extensions trompeuses : N » (N >= 1) ;
    - la base SQLite du projet contient extension_mismatch=1 pour ce
      fichier (sqlite3 ou requête via vigil_census_query.py --mismatched) ;
    - l'export TSV contient les nouvelles colonnes extension_mismatch /
      expected_format ;
    - le rapport PDF census contient la section « Extensions trompeuses »
      avec le fichier listé.
- [ ] Recensement SANS fichier trompeur : section présente avec « Aucune
    extension trompeuse détectée » (pas d'erreur, pas de tableau vide).
- [ ] Fichiers sans extension / extension inconnue (.xyz, fichiers système
    Windows) : jamais flagués.

ÉTAPE 4.2/4.3 — AUDIT DE FORMAT + REQUÊTES INDEX
--------------------------------------------------------------------------------
- [ ] `python3 scripts/analyse/vigil_format_audit.py --index <census.sqlite>
    --out /tmp/audit.json` s'exécute sans erreur sur l'index du projet.
- [ ] Cible extension trompeuse : le JSON liste le fichier avec sa signature
    locale (ex. « Executable Windows (PE/COFF) » pour un exe renommé .jpg).
- [ ] Cible forte entropie : un fichier de données aléatoires/chiffrées
    (ex. sortie de /dev/urandom > 1 Mo, extension .bin) est flaggé
    high_entropy=true.
- [ ] `python3 scripts/analyse/vigil_census_query.py --index <census.sqlite>
    --mismatched` : ne retourne QUE les fichiers trompeurs (TSV).
- [ ] Même requête avec --octet-stream, --mime image/, --extension jpg :
    résultats cohérents, chemins absolus sous /investigation.
- [ ] binwalk absent : l'audit fonctionne quand même (signatures locales,
    binwalk_available=false dans le JSON, aucune erreur).

ÉTAPE 4.4/4.5 — RECHERCHE DE MENACES (ORCHESTRATEUR)
--------------------------------------------------------------------------------
- [ ] `bash -n scripts/clamav/vigil_malware_hunt.sh` passe.
- [ ] Bouton « Recherche de menaces » : confirmation affichée (5 étapes),
    konsole s'ouvre, utilisateur demandé (sélection numérotée + q).
- [ ] Sans projet actif : arrêt propre avec message explicite (l'index est un
    livrable signé, il exige un projet).
- [ ] Chaîne complète sur clé de test (avec un exe renommé .jpg + un fichier
    urandom .bin + un fichier sain) :
    - étape 1 : montage RO (triage USB habituel) OK ;
    - étape 2 : recensement SANS PDF census individuel (aucun
      rapport_census_*.pdf généré pendant la chaîne) ;
    - étape 3 : audit ciblé — les 2 fichiers suspects ressortent ;
    - étape 4 : ClamAV --all (barre de progression habituelle) ;
    - étape 5 : démontage PUIS un SEUL PDF consolidé
      (rapport_multi_*.pdf) avec sommaire : census / formataudit / clamav ;
    - le PDF consolidé liste l'exe déguisé et le fichier à forte entropie ;
    - une copie du PDF est dans le dossier du projet.
- [ ] Rapport consolidé : aucune section « erreur » si tout s'est bien passé.
- [ ] Après la chaîne : /investigation vide (démontage complet).

ÉTAPE 4.6 — GUI
--------------------------------------------------------------------------------
- [ ] Page d'accueil : le bouton s'appelle « Recherche de menaces » (plus
    « Faire un scan antivirus »), sous-titre explicite, icône bouclier.
- [ ] `python3 -m py_compile gui/vigil_main_gui.py` passe.
- [ ] Aucune erreur console au démarrage de la GUI.

NOTES PHASE 4
--------------------------------------------------------------------------------
- L'ancien bouton « Faire un scan antivirus » (vigil_clamav_full_scan.sh)
  n'est plus référencé par la GUI ; le script reste présent en CLI.
- Le PDF consolidé de la recherche de menaces ne contient PAS de PDF census
  individuel : les résultats du recensement sont une section du multi.

--------------------------------------------------------------------------------
ÉTAPE 4.7 — FAUX POSITIFS EXTENSIONS TROMPEUSES (CORRECTION)
--------------------------------------------------------------------------------
- [ ] `bash -n scripts/analyse/vigil_census.sh` passe.
- [ ] Recensement sur clé contenant : un fichier .txt VIDE (0 octet), un .doc
    créé par LibreOffice, un .jpg sain, un exécutable renommé .jpg :
    - « Extensions trompeuses : 1 » (seul le faux .jpg ressort) ;
    - dans le TSV/SQLite : vide.txt extension_mismatch=0, libre .doc
      extension_mismatch=0 (mime windows/cdfv2 toléré), fake.jpg=1 ;
    - section « Extensions trompeuses » du PDF census : uniquement le
      faux .jpg.
- [ ] Recensement GUI (page Analyse > Recensement) : même comportement.
- [ ] Recherche de menaces complète : l'audit ciblé ne traite que le faux .jpg
    (le .txt vide et le .doc LibreOffice n'apparaissent pas dans la section
    formataudit du PDF consolidé).

--------------------------------------------------------------------------------
ÉTAPE 4.8 — RAPPORT UNIQUE « RECHERCHE DE MENACES » (USBHID CONSOLIDÉ + NOM)
--------------------------------------------------------------------------------
- [ ] `bash -n scripts/clamav/vigil_malware_hunt.sh` et
    `bash -n scripts/analyse/vigil_usb_mount.sh` passent.
- [ ] Recherche de menaces complète (clé saine) : le PDF final est un SEUL
    rapport consolidé dont la PREMIÈRE section est le triage USB, puis
    les menaces par ordre de gravité, le recensement (informatif) en
    dernier (sommaire : usbhid / clamav / formataudit / census) — aucun
    rapport_usbhid_*.pdf autonome n'apparaît dans /opt/vigil/rapports.
- [ ] Montage autonome (GUI « Monter un périphérique de stockage », hors
    chasse) : le rapport_usbhid_*.pdf autonome est toujours généré
    (comportement inchangé).
- [ ] Nom du rapport : après le choix de l'utilisateur, le prompt « Nom du
    rapport » apparaît :
    - Entrée seule → rapport_menaces_<jj-mm-aaaa>_<hh>h<mm>m<ss>s.pdf ;
    - nom « Clé USB — Suspicion » →
      cle-usb-suspicion_rapport_menaces_<...>.pdf (minuscules, accents
      supprimés, espaces → tirets) ;
    - nom invalide (que des caractères spéciaux) → message d'erreur et
      nouvelle demande.
- [ ] Ducky seul : brancher UNIQUEMENT le clavier suspect (Lenovo BadKB) et
    le bloquer → le montage s'arrête au triage, le rapport consolidé est
    quand même généré (section usbhid seule, nom honoré), script termine
    proprement.
- [ ] Mode autonome : AUCUN projet requis — la chasse part sans projet
    actif comme avec un projet actif, sans prompt projet, sans arrêt.
- [ ] data/active_project n'est ni lu ni écrit pendant toute la chasse
    (avant/après : contenu identique ou fichier absent).
- [ ] Page de garde du rapport : la ligne « Projet » affiche
    « Recherche de menaces ».
- [ ] Le rapport consolidé n'est PAS copié dans un dossier de projet
    (seul /opt/vigil/rapports/ contient le PDF).
- [ ] Dossier hunt/ : créé à la racine du projet, purgé au début de
    chaque chasse (index census_*.sqlite/.tsv, collect/, logs), tout le
    temporaire de la chasse y vit, rien n'est écrit dans /tmp ni dans
    data/projects/.
- [ ] Chaîne de custody de la chasse : hunt/chain_of_custody.json
    alimenté par TOUTE la chaîne — événements de la chasse
    (démarrage, étapes, ClamAV, clôture) ET événements détaillés des
    sous-scripts : triage USB (baseline, HID, blocage), set_ro,
    hash_calculation (avec la valeur du hash), mount, integrity_check
    (hash initial vs recalculé), umount, set_rw, cleanup, census
    (start/fin). En succès ET en erreur (provoquer un échec volontaire
    pour vérifier l'entrée error).
- [ ] Sans data/active_user : l'utilisateur choisi au prompt de la chasse
    est propagé à toute la chaîne — le recensement ne s'arrête plus avec
    « Aucun utilisateur actif sélectionné », la bannière du montage
    affiche l'opérateur (pas « (no-user) »), et la chasse se termine
    avec 0 erreur.
- [ ] Détail du démarrage dans le PDF : la ligne « hunt/start » ne
    répète pas l'opérateur (déjà tracé par la colonne Opérateur).
- [ ] Rapport consolidé : le sommaire liste la section « Chaîne de
    custody (journal des actions) » ; la section affiche le TABLEAU
    chronologique (horodatage jj/mm/aaaa HH:MM:SS, opérateur, action,
    statut coloré vert/rouge, détail) avec une ligne par action de la
    chasse.
- [ ] Cas ducky seul (triage stoppé) : le rapport contient quand même
    les sections usbhid et custody (entrée « triage/alert »
    présente dans le tableau).
- [ ] Deux chasses successives : hunt/ ne contient qu'un seul jeu de
    livrables (les fichiers de la chasse précédente, journal de
    custody compris, sont purgés).
- [ ] Purge finale de hunt/ : à la toute fin de la chasse (après le PDF,
    export refusé), hunt/ est VIDE — ni chain_of_custody.json, ni index
    census, ni collect/ — seul le dossier hunt/ reste. Vérifier aussi
    sur les sorties anticipées : ducky seul (triage stoppé) et échec
    du montage.

Tests export des preuves (fin de chasse, PDF généré) :
- [ ] Export accepté : répondre « o » à la question, choisir un dossier
    via la boîte de dialogue système (kdialog/zenity) → l'archive
    export_menaces_<jj-mm-aaaa>_<hh>h<mm>m<ss>s.tar.gz est créée dans le
    dossier choisi et contient TOUT hunt/ + le rapport PDF de la chasse
    (tar -tzf : hunt/..., rapport_menaces_*.pdf) ; le fichier
    .sha256 adjacent contient le checksum de l'archive et
    `sha256sum -c export_menaces_*.sha256` passe ; hunt/ est vidé après.
- [ ] Export refusé (Entrée) : hunt/ est vidé, aucune archive créée,
    le PDF reste dans rapports/.
- [ ] Boîte de dialogue annulée (ou destination inexistante/non
    inscriptible) : message « hunt/ CONSERVÉ », hunt/ intact, aucune
    archive — la purge est annulée.
- [ ] Échec d'archive/checksum (destination en lecture seule simulée) :
    purge annulée, hunt/ conservé.
- [ ] Cas ducky seul (triage stoppé) : la question d'export est aussi
    proposée avec le rapport de triage ; export accepté → archive
    contenant hunt/ + le PDF de triage, puis hunt/ vidé.
- [ ] Cas échec du montage : pas de question (pas de PDF), purge directe
    de hunt/.
- [ ] Entrée « export » dans le tableau de custody du PDF quand la
    chasse exporte (success) ou échoue (error) avant purge.



---

## Annexe 3 — post-install-checked.txt

Import de la liste existante sur `main`, blob `c544066a7751f3dc807f0570de780a6fa62e348c`. [Source historique](https://github.com/Gvte-Kali/vigil/blob/main/post-install-checked.txt). Statuts d'origine conservés ; les éléments ouverts historiques restent à arbitrer selon les phases actives ci-dessus.

Recette du poste installé
- [ ] Depuis un compte ordinaire, suivre docs/fr/installation/README.md sur
    une VM Parrot ou Debian fraîche. Préparer un instantané de départ.
- [ ] Vérifier les trois lanceurs, le raccourci et l’inventaire APT.
- [ ] Configurer l’entité et l’opérateur, puis initialiser les signatures ClamAV.
- [ ] Vérifier le parcours USB avec un support synthétique et la restauration
    des protections en quittant. Suivre docs/fr/development/native-recette.md.
- [ ] Refaire la recette après la remise à zéro décrite dans
    docs/fr/installation/desinstallation.md.

Les réglages KDE (favoris Dolphin, actions de bords d’écran et panneau)
et l’accès distant sont propres au poste. Ils sont à régler séparément
lorsqu’ils font partie de sa configuration.

