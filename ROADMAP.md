# Vigil 2.0 : roadmap consolidée et reste à faire

Document de référence pour le développement et les tests de Vigil 2.0. État de référence : 6 décembre 2026 ; consolidation documentaire : 7 décembre 2026. Les éléments historiques non explicitement validés restent à arbitrer. Les phases P0 à P5 pilotent les priorités ; Docker et Podman restent en dernière phase.

## Statuts et règles de suivi

- `[x]` : validation acquise dans le périmètre et à la date indiqués ; ne pas assimiler à une validation de la dernière version.
- `[ ]` : action ou recette restante, ou statut à confirmer. Un test de non-régression ouvert ne signifie pas que la fonctionnalité est cassée.
- ROADMAP.md est la référence active unique ; les anciennes listes sont des archives consultables, pas des listes à maintenir en parallèle. Les détails validés sont regroupés en jalons. Les exigences historiques non confirmées restent à arbitrer.
- Pour chaque validation future, consigner le commit, l'environnement, le type de test (automatique ou physique), le résultat et la preuve. Ne pas confondre livré, testé automatiquement et validé par l'utilisateur.

## Acquis et décisions

- [x] Scan antivirus automatisé validé sur essais réels (Standard et Approfondi ; cinq statuts globaux).
- [x] Acquisition RAW et clonage validés sur essais réels.
- [x] Socle Core/SQLite, affaires, preuves, audit et archives livré ; parité et recette inter-postes encore ouvertes.
- [x] Socle CLI, shell, Qt et Textual livré ; TUI partiellement opérationnelle.
- [x] Catalogue de signatures et socle ClamAV/YARA, Office/PDF/LNK livrés ; non-régression et qualification encore ouvertes.
- [x] Rapports PDF consolidés fonctionnels, langue indépendante de l'interface et optimisation de densité ; améliorations restantes.
- [x] Premier socle d'installation native et profils validés sur Debian 13 en environnement isolé ; recette privilégiée multi-Linux encore ouverte.
- [x] Presets, filtres, multi-scans et normalisation des noms de scripts : validations historiques conservées, parité à vérifier.
- [x] Centre des tâches GUI retiré ; runner Core conservé.
- [x] Décision du 7 décembre : travailler exclusivement sur `main`.
- [x] Décision du 7 décembre : `vigil` sans argument affiche l'aide CLI ; `vigil shell`, `vigil tui`, `vigil gui` ouvrent leurs interfaces respectives. Décision validée, implémentation à vérifier.

Conserver logo, Graphite/Cyan, FR/EN, accessibilité sans dépendance exclusive à la couleur, JSON et lecture seule. Pas de troisième profil antivirus ni de Centre des tâches GUI.

CI de référence : `8e04bd7`, aide CLI, shell et localisation au vert ; `tests/test_usb_triage_selection.py:81` attend `[2] /investigation/b` et obtient `[2] · /investigation/b`. Assertion de présentation distincte du scan validé. YARA ignoré, non en échec. Les 318 tests et six workflows réussis au jalon `744b17c` ne prouvent pas la réussite de la CI actuelle.

## P0. Clôturer les chantiers en cours

### Recette des correctifs — lot 2 (7 décembre 2026)

Parrot OS, commit testé `818a7af` : 15 validés, 2 anomalies, 3 non testés sur 20 essais. Détail dans [tests.txt](tests.txt).

- [x] Ouverture d’une affaire et aperçu puis ouverture externe ponctuelle d’une preuve DOCX locale sans support monté ; Vigil reste ouvert et preuve originale intacte lors de cet essai.
- [x] Fermeture d’affaire : bouton, annulation, sortie du contexte sans suppression, réouverture avec preuves.
- [x] Montage USB avec SHA-256 complet : progression et bilan validés, anciennes lignes non répétées, second logo supprimé, messages MIME et PDF validés.
- [x] Démontage USB fonctionnel : code 0 ; journal complémentaire confirmant la vérification d’intégrité et le nettoyage du point de montage.
- [ ] Stabilité critique : clics rapides sur plusieurs preuves provoquent un arrêt inattendu signal 11 (SIGSEGV). La nouvelle trace SIGSEGV confirme Shiboken::Object::destroy dans un thread secondaire. Le correctif fcd2434 remplace les workers Qt temporaires par un exécuteur Python mono-thread et un timer GUI ; cause exacte et disparition du crash à confirmer. Diagnostiquer et recetter la navigation rapide et les ouvertures externes répétées.
- [ ] Vérifier le refus de fermeture d’affaire lorsqu’un support d’investigation reste monté ; contrôle des opérations en cours à recetter séparément.
- [ ] Démontage : correctif e5a18fc livré (panneaux de contexte et étapes, bilan unique et compteurs d’intégrité ; refus si inventaire non vérifiable). Recette ouverte ; le journal montre encore anciens titres, panneaux de largeurs/styles différents et résultats redondants. Recette spécifique du rendu de progression SHA-256 non réalisée.
- [ ] Montage : session visuelle unique et absence de bordures orphelines à confirmer séparément ; ne pas remettre en cause les critères validés.
- [ ] Bilan et nom de destination des copies : anomalie distincte encore sans détail ; aucun correctif spécifique validé.
- [ ] Tests automatiques de fermeture et assertion USB ajustés dans `2275ece` et `870ab74` ; exécution CI non confirmée.

### Développement et recette
- [ ] Réconcilier le test USB avec le rendu voulu. Vérifier séparément l’identité de l’entrée, les indices, stderr interactif et stdout machine. Relancer toute la CI antivirus, y compris le contrôle des règles YARA actuellement ignoré.
- [ ] Recette antivirus ciblée sur Parrot (lot 2 : montage et démontage fonctionnels, rendu du démontage encore à corriger, erreur PPT non retestée) : fichier de test non dangereux, fichier sain, archive chiffrée, Office ancien ou non lisible, gros fichier, moteur silencieux, erreur partielle, interruption et affaire avec support déjà monté. Vérifier le traitement de l’erreur .ppt et du démontage signalés dans Vigil 4 sur la version réellement installée, sans affirmer qu’ils persistent. Garder la détection positive même si un contrôle échoue ; séparer verdict, couverture, exclusions, erreurs et codes de sortie. Comparer terminal, JSON, PDF et journaux.
- [ ] Finaliser le moteur de rendu commun. La recette manuelle Parrot du 7 décembre 2026 (commit testé non renseigné) a validé 10 essais, signalé 4 anomalies et laissé 6 essais non réalisés ; détail dans [tests.txt](tests.txt). Le chantier global reste ouvert.
  - [x] Ouverture de Vigil et terminal d'activation des protections ; ouverture d'une affaire existante ; sortie de Vigil et bilan de fermeture.
  - [x] Montage et démontage d'un stockage externe dans `/stockage`.
  - [x] Copie d'un fichier et d'un dossier dans l'affaire (hors bilan et nom de destination).
  - [x] Mise à jour ClamAV en ligne et mise à jour des signatures depuis USB.
  - [x] Lancement d'un recensement sur clé USB (hors validation du bilan final et des rapports).
  - [ ] Corriger puis recetter les quatre anomalies déclarées :
    - [ ] Fermeture d'affaire : action explicite et réouverture validées au lot 2 ; restent la recette du refus en présence d'un montage et le contrôle des opérations en cours.
    - [ ] Montage USB : lot 2 valide le SHA-256 complet, sa progression, l'absence de répétition des lignes de progression au bilan, le logo unique et les messages MIME/PDF. Confirmer séparément la session unique, les bordures, la largeur et l'ordre du bilan. Ne pas modifier les protections ni la politique d'intégrité.
    - [ ] Démontage USB : intégrité SHA-256 vérifiée, démontage et nettoyage réussis, code 0 ; unifier les cadres et la progression, supprimer le mélange d'anciens titres et du nouveau rendu.
    - [ ] Bilan de copie et nom de destination : anomalie initiale maintenue ouverte, détail spécifique non fourni ; ne pas la confondre avec le crash DOCX.
- [ ] Priorité de stabilité : crash SIGSEGV (signal 11) lors de clics rapides sur plusieurs preuves au commit `818a7af`, version 2.0.0a1. Aperçu et ouverture ponctuelle DOCX sans support validés au lot 2 ; répétition de l'ouverture externe non testée. Nouvelle trace native reçue ; correctif fcd2434 livré. Reproduire sur fixtures et recetter sans altération de preuve. Le journal signale les zones démontées et aucune restauration requise. Cause du nouveau crash non établie.
  - [ ] Recetter l'annulation depuis le menu de sélection, l'installation/actualisation YARA, l'affichage des signatures déjà à jour, les analyses bureautique et images, l'affichage final et la génération des rapports.
  - [ ] Terminer les migrations résiduelles et inventorier les autres scripts d'analyse et opérations annexes. Vérifier « Informations complémentaires » en haut, clear après le nom de rapport, positifs dans les cadres, numéro [1] en évidence et retours à la ligne, NO_COLOR, terminaux étroits et sorties non interactives. RAW/clonage : non-régression de la ligne dédiée, débit/phase/volume et bilan compact durée + intégrité. Compteurs et ETA seulement si mesurables.
- [ ] Améliorer les PDF déjà fonctionnels et recetter FR/EN : couverture avec logo entité en grand, logo Vigil en en-tête récurrent, nom de rapport propre, entité, opérateur, date/affaire, commentaire, signature, verdict et réserves. Sommaire, identification support avec série et RO, moteurs/signatures au début, avertissement base vieillissante et « scan incomplet » quand pertinent. Corrélation par chemin et provenance, regroupements par fichier, arborescence des extensions trompeuses, couleurs + symboles compatibles daltonisme. Mesurer la densité sur supports représentatifs, en A4 et en niveaux de gris ; conserver chemins, règles, limites, empreintes et données exhaustives dans le rapport ou une annexe référencée.
- [ ] Consolider la maintenance ClamAV/YARA : mises à jour en ligne et paquet signé hors ligne, état et âge des signatures, catalogue CLI/TUI/GUI (installation par sélection ou tout, suppression, état et logs), validation avant activation, caches vérifiés, provenance/version/empreinte, dédoublonnage, exclusion des règles obsolètes et qualification PDF/Android/virtualisation. Règles Analyst non dégradées ; correspondance générique ≠ malware. Continuer à réduire les faux positifs sur documents légitimes ; envisager clamd seulement en option après vérification. Pas de nouveau profil de scan.

### Tests de non-régression P0
- [ ] Syntaxe bash/Python des fichiers modifiés, CI complète, GUI sans erreur, orchestration multi-scans et custody, PDF et copies locales ; vérifier le scan autonome et celui en affaire sans démontage intempestif.
- [ ] Recensement et recherche de menaces : fichiers trompeurs, vides, sans extension ou inconnus, documents légitimes, entropie élevée, binwalk absent, index SQLite/TSV et requêtes, rapport unique, export accepté/refusé/annulé/en erreur, mode autonome et en affaire, nettoyage et journalisation. Arbitrer conservation des runs vs purge historique avant changement de politique ; ne jamais supprimer les preuves d'autres runs ou affaires.

## P1. Protection du poste et parité des parcours existants
- [ ] Établir la matrice GUI/TUI/CLI/shell/scripts : même service Core, contextes et résultats structurés, traduction, contrat JSON, preuve par parcours. Vérifier et si nécessaire aligner `vigil` sans argument sur l'aide CLI (pas de shell ou TUI automatique), conserver `vigil shell`, `vigil tui`, `vigil gui`, `--help`, `--version`, alias compatibles, aide compacte, arborescence et autocomplétion. Tester avec et sans TTY et préserver stdout JSON.
- [ ] Triage et montages : identité revérifiée, /investigation strictement RO, /stockage séparé RW, lecture bloc directe pour RAW, interdiction de démonter pendant une opération, journal d’audit. Harmoniser USB et images, contrôler les formats réellement supportés (RAW/DD/IMG/ISO/E01, GPT/AFF/MTP à qualifier selon capacité). Rejouer « invalid storage context » seulement si reproductible ; tester conflit, débranchement, annulation et restauration après arrêt brutal. Contrôler SHA-256 et distinguer validation rapide d’une empreinte intégrale. Recette sur VM puis supports jetables ; le RO logiciel ne remplace pas un bloqueur matériel.
- [ ] Privilèges précis, pas de sudo général sans mot de passe, opérations sensibles bornées, analyseurs isolés, confirmations et restauration système vérifiée. Installation native : XDG, dépendances, profils d’installation, purge/réinstallation, mise à jour et diagnostic. Priorité Parrot/Debian puis Ubuntu/Kali/Fedora/Arch-Omarchy/openSUSE selon la matrice ; noter seulement ce qui a été réellement testé. Terminal, SSH/headless, X11/Wayland/Hyprland. Ne pas déclarer un bug ancien encore présent sans reproduction.
- [ ] Textual partiellement opérationnel : terminer la parité : Dashboard unique ; Investigation avec Affaire en cours et Actions rapides Acquisition/Antivirus/Stockage ; Système/Configuration Entité et Catalogue. Sources, Explorateur, Preuves, Analyses, Historique, Rapports, Export dans l’affaire. Souris/clavier, sélecteur fichiers/dossiers, clic métadonnées/HEX/ASCII et ouverture externe sur copie contrôlée. Préserver la GUI Qt pendant la migration puis la raccorder au même Core ; aucune suppression sans preuve de parité.
- [ ] Affaires et preuves : export « Créer l’archive complète » réellement réimportable sur un second poste, variantes immuables, intégrité, provenance et journal, noms de copies liés au support et non « contenu ». Recetter archives et migrations sans perdre les formats anciens ni les preuves. Scanner un support d’affaire déjà monté sans le remonter/démonter.

### Tests de non-régression P1
- [ ] Recette VM Parrot/Debian fraîche depuis un compte ordinaire : installation, profils, lanceurs/raccourci, inventaire APT, entité/opérateur, signatures, clé de mise à jour officielle, purge et réinstallation ; puis distributions et environnements graphiques cibles.
- [ ] USB physique en VM/poste jetable : baseline, HID composite, whitelist/blacklist et restauration udev, périphérique déjà présent ou tardif, sélection et rafraîchissement, identités/indices, annulation, absence de support, rapport et custody, protections bloc/RO/RW, conflits et interruption ; vérifier la préservation des périphériques de travail. Ne pas traiter MTP comme RO garanti.
- [ ] Parcours GUI puis TUI : sélecteurs, filtres, presets, multi-scans, paramètres, défilement, terminaux et Chafa FR/EN, affichage des copies, dialogues, export/import et SHA-256 ; fixture et second poste, crash et restauration. Références : `docs/fr/development/tui-parity.md` et `docs/fr/development/native-recette.md`.

## P2. Supervision, workflows personnalisés et recherche
- [ ] Dashboard d’enquête avec état affaire, opérateur, protections, supports, étapes faites/restantes. Historique des exécutions, file durable, suivi CPU/RAM/E/S/espace, erreurs, annulation et nouvelle tentative ; reprise/checkpoint seulement où le contrat le garantit. Pas de daemon permanent côté Analyst par défaut.
- [ ] **Éditeur de workflows dans une fenêtre** : l’utilisateur compose son scénario à partir de ses modules, au-delà de presets fixes. Sélection, ordre, paramètres, contrôle des dépendances/capacités, sauvegarde versionnée, import/export, réutilisation, annulation et reprise si sûre. Aucun privilège implicite, écriture sensible toujours confirmée, journal par étape. Ne pas commencer avant la stabilisation demandée.
- [ ] Recherche globale/indexation, filtres/tableaux avancés, tags/annotations/favoris/collections, comparaison de preuves, inventaires et acquisitions. Prolonger la corrélation AV déjà disponible vers une fiche de preuve explicable (type apparent/réel, chemins, provenance, moteurs, limites), sans double comptage ni score opaque.

## P3. Modules DFIR supplémentaires
- [ ] Par lots : registre Windows et USB, EVTX, Prefetch/Amcache/Shimcache, LNK/Jump Lists, MFT/USN, miniatures, PE et BOOTSTAT ; puis navigateurs/SQLite, EXIF et journaux Linux selon périmètre validé. Préserver contexte, provenance, tests synthétiques et lecture seule. Pas de collecte de secrets hors périmètre probatoire autorisé.
- [ ] Timeline multi-sources : provenance et nature des horodatages, UTC/fuseaux, filtres, export CSV/JSON et corrélation expliquée. Comparaison différentielle. Recherche de supprimés et récupération/carving guidé séparés des scans RO, sortie contrôlée vers /stockage, hash et traçabilité. IOC et rapports différentiels dans le backlog retenu ; STIX, Plaso/Timesketch et formats historiques supplémentaires à confirmer avant de les engager.

### Recette des nouveaux modules
- [ ] Pour chaque module : syntaxe et aide, absence de support, fixture synthétique et support RO, contexte, provenance, PDF/JSON, custody, absence d'écriture sur source, catalogue et interfaces, orchestrateur si approprié, dépendances et documentation ; validation humaine avant lot suivant.

## P4. Industrialisation et release native
- [ ] Registre et catalogue extensibles : manifestes, capabilities, versions, dépendances, import/activation/désactivation et rollback. Pour les tiers, provenance, revue, signature et isolation avant exécution. Rapports personnalisables (module/preuve/affaire), manifestes SHA-256, exports figés et reproductibles, historique versions/signatures. Rapport HTML hors ligne, fixtures et diagnostic de performances à planifier par lot sans remplacer le PDF.
- [ ] Tests unitaires + intégration + sécurité + paquets, migration et rollback, recette sous OS cibles et améliorer la doc Graphite FR/EN déjà réécrite (installation, premiers pas, fonctions, interfaces, aide et traduction des scripts historiques). Pas de retrait d’un parcours ancien avant parité et validation. Publier la release native d’abord. **Docker et Podman restent en dernière phase**, facultatifs et sans retirer l’installation native.

## P5. Vigil Kiosk : chantier séparé, entièrement à développer
- [ ] Libre-service séparé de Vigil Analyst : compte dédié non administrateur, session graphique verrouillée et service système privilégié limité aux opérations nécessaires. Lancer seulement après stabilisation USB/AV. Ce service appartient au kiosque et ne change pas la politique Analyst.
- [ ] Définir le parcours prêt → contrôle du support → scan protégé RO → résultat avec limites → retrait → session suivante propre. Ni shell ni navigation libre, aucun exécutable ouvert depuis le support, séparation des affaires et de la maintenance administrateur. Choisir la politique de rétention et de restitution avec Kali.
- [ ] Valider le cloisonnement et le refus d’écriture, USB composite, abandon/débranchement/crash/coupure, absence de fuite entre utilisateurs, bornes de temps/espace, journal et reprise. En cas d’échec ou d’inspection incomplète, ne pas afficher de feu vert. Poste dédié, supports jetables et pilote limité avant ouverture du service.

## Dernière phase — Docker et Podman

- [ ] Après release native multi-Linux et validation de la parité et des protections, définir puis tester l'empaquetage facultatif Docker et Podman, documenter l'isolation et l'accès aux périphériques, et préserver l'usage natif sans ces moteurs.



## Backlog historique à arbitrer (non engagé)

- [ ] Décider du recensement automatique après montage, de la mutualisation de l'index avec les modules (conserver le mode autonome), des seuils d'entropie et de la qualification des extensions inconnues.
- [ ] Évaluer les modules complémentaires historiques : clés produit/BOOTSTAT, empreintes multi-algorithmes, SQLite/ESEDB, encodages, indexation avancée, Xbox/XTAF, MTP/Android, captures visuelles de custody. Toute collecte sensible reste strictement limitée au périmètre probatoire autorisé. Évaluer les dépendances avant engagement.
- [ ] Vérifier les contrats historiques F01–F27 et la matrice de parité avant retrait de composants ; ne pas réintroduire les anciens parcours contradictoires.

## Références et suivi

- Source active unique : ce fichier. Les détails historiques sont consultables dans le [snapshot de la consolidation](https://github.com/Gvte-Kali/vigil/blob/823ab295256473eecbf5f5fb0c8ea4e99699b23b/ROADMAP.md), [todo.txt](https://github.com/Gvte-Kali/vigil/blob/823ab295256473eecbf5f5fb0c8ea4e99699b23b/todo.txt), [todo_tests.txt](https://github.com/Gvte-Kali/vigil/blob/823ab295256473eecbf5f5fb0c8ea4e99699b23b/todo_tests.txt), [tests.txt](https://github.com/Gvte-Kali/vigil/blob/823ab295256473eecbf5f5fb0c8ea4e99699b23b/tests.txt) et [post-install-checked.txt](https://github.com/Gvte-Kali/vigil/blob/823ab295256473eecbf5f5fb0c8ea4e99699b23b/post-install-checked.txt). Les anciens statuts ne sont pas automatiquement des exigences actives ; les détails encore pertinents sont à rapprocher des lots lors de leur recette.
- [Commit de référence](https://github.com/Gvte-Kali/vigil/commit/8e04bd744ce0c2cd23665a754ef4547523706fee) et [job CI USB](https://github.com/Gvte-Kali/vigil/actions/runs/47131910317/job/144343604877) ; [documentation](https://gvte-kali.github.io/vigil/).
- Prochain lot : recette du correctif Qt et du démontage, refus de fermeture avec support monté et ouvertures DOCX répétées ; préciser le défaut de bilan de copie ; poursuivre les autres essais ouverts et vérifier la CI USB séparément.
