# Vigil 2.0 : roadmap consolidée et reste à faire

Document de référence pour le développement et les tests de Vigil 2.0. État de référence : 6 décembre 2026 ; consolidation documentaire : 7 décembre 2026. Les éléments historiques non explicitement validés restent à arbitrer. La refonte des workflows d’investigation est désormais prioritaire et bloquante ; les phases P0 à P5 historiques reprennent après sa validation. Docker et Podman restent en dernière phase.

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
- [x] Lot 8 : `vigil` sans argument affiche l’aide CLI avec et sans TTY. Les commandes `vigil shell`, `vigil tui` et `vigil gui` restent explicites.

Conserver logo, Graphite/Cyan, FR/EN, accessibilité sans dépendance exclusive à la couleur, JSON et lecture seule. Pas de troisième profil antivirus ni de Centre des tâches GUI.

Dernière validation des lots stockage, commit `ff15cdc` : 366 tests locaux réussis, 0 échec, 0 ignoré. Cinq workflows GitHub Actions au vert. La recette physique reste ouverte ; détail dans tests.txt.

## Priorité absolue — Refonte des workflows d’investigation (8 décembre 2026)

**Branche dédiée : `rework-core-modules`**, créée depuis `main` après l’audit complémentaire. Tous les lots R1–R7, corrections et recettes associés sont livrés sur cette branche. `main` reste stable ; aucune fusion sans validation explicite de l’utilisateur. Codex peut auditer, concevoir et implémenter par lots autonomes, documenter les choix techniques réversibles et exécuter les tests disponibles. Solliciter l’utilisateur uniquement pour les décisions fonctionnelles, de sécurité, de compatibilité ou d’architecture irréversibles, ainsi que les recettes humaines nécessaires. La validation technique R1 peut être documentée par Codex pour les choix réversibles conformes aux décisions acquises ; toute décision structurante non résolue doit être soumise avant le lot dépendant.

Architecture cible approuvée par l’utilisateur : Vigil est un environnement forensique centré sur l’affaire, ses sources, ses preuves et ses résultats structurés. Construire les évolutions futures autour de ce socle, jamais en parallèle. Ce chantier est bloquant pour toutes les autres évolutions (P0–P5, migrations visuelles isolées, nouveaux modules, Kiosk, conteneurs). Les acquis, recettes ouvertes et tâches historiques restent conservés mais différés ; les corrections indispensables à la sécurité, à l’intégrité ou au déroulement de la refonte sont traitées dans ce cadre.

### Décisions d’architecture validées

- [x] Séparer moteurs spécialisés, workflows orchestrés, résultats structurés et rapports PDF consolidés.
- [x] Conserver antivirus (deux profils et cinq verdicts existants) et entropie comme analyses utilisables ; réutiliser l’index du montage, retirer le recensement en tant qu’analyse indépendante après validation de son remplacement.
- [x] Gros fichiers : filtre/indicateur d’exploration ; cryptographie, archives et formats : moteurs de recherche de données dissimulées/chiffrées ; bureautique : investigation documentaire ; images/audio/vidéo : investigation multimédia.
- [x] Cible fonctionnelle : menaces, données dissimulées/chiffrées, documents, multimédia, chronologie, traces système, récupération, recherche d’indicateurs (IOC). Les nouveaux moteurs arrivent après le socle et la migration des moteurs historiques.
- [x] Workflows prédéfinis et personnalisables, périmètres support/dossier/fichiers/preuves, résultats consultables dans l’affaire et l’explorateur, qualification humaine, rapports workflow/preuve/affaire régénérables sans réanalyse. Architecture générale approuvée ; détails à concevoir et recetter.

### Périmètre des interfaces — décision utilisateur du 8 décembre 2026

- [x] TUI Textual mise en sommeil : GUI Qt principale, CLI, shell interactif, Rich et moteur graphique commun conservés. Aucun développement de parité TUI pendant la refonte ; conserver le code, la dépendance, les commandes, les tests et les chemins partagés en l’état.
- [ ] En fin de projet uniquement : décider du retrait technique de la TUI après audit complet des dépendances et recettes de non-régression GUI/CLI/terminal. Ne supprimer aucun composant Textual ni chemin partagé avant cette échéance.
- [ ] En fin de projet : recette GUI Qt sous X11, Wayland et Hyprland/Omarchy, incluant lancement, fenêtres, dialogues, terminal externe et protections ; hors priorité actuelle.

### R1 — Audit et contrats (premier lot, avant toute modification métier)

- [x] Inventaire initial des dix manifestes : archives, audio, bigfiles, census, clamav, crypto, entropy, images, office, videos ; scripts complémentaires de formats et visages identifiés.
- [x] Auditer implémentations, entrées/sorties, dépendances, privilèges, écritures, parcours GUI/CLI/shell, rapports et tests (TUI hors périmètre fonctionnel, dépendances partagées à préserver) ; cartographier réutilisation, adaptation et retrait.
- [x] Auditer Core/SQLite, index du montage, identité des sources, preuves, audit, exports et migration des affaires existantes.
- [x] Définir le contrat versionné moteur/workflow/résultat : identifiants stables, provenance, paramètres, versions/signatures, dates, état d’exécution, couverture, erreurs, observations, références de fichiers et empreintes ; séparer constat, gravité et qualification humaine.
- [x] Définir modèle de persistance et migrations réversibles, politique de lecture seule, confinement des analyseurs, limites de ressources et absence de transfert externe ; définir comportement support démonté/remplacé, annulation et reprise sûre.
- [x] Schéma et critères de recette présentés en R1.3 et synthétisés à l’utilisateur avant le socle.

#### R1.1 — Audit statique initial (base `e07d8ef`, 8 décembre 2026)

- [x] Manifestes et points d’entrée historiques lus ; dix modules et deux compléments identifiés. Les scripts archives/crypto, audio/vidéo, images, office, bigfiles et entropy refont généralement la sélection des fichiers et produisent TSV/JSON/PDF propres. `vigil_format_audit.py` utilise déjà l’index. Antivirus conserve son orchestration et ses deux profils.
- [x] Core et stockage examinés : `vigil/storage.py` schéma 6, tables affaires, opérateurs, preuves, copies, audit, provenance d’archives ; pas de tables de sources/index/exécutions/résultats de workflows. `vigil/core.py` manifestes Pydantic v1 ; `vigil/adapters.py` crée des dossiers d’exécution et journalise la demande, conserve les logs et codes de sortie, mais ne normalise pas les résultats. `vigil/reporting.py` publie un instantané JSON de preuves/audit et recense les PDF. Archives v3, import v2/v3.
- [x] Index du montage examiné : `quick_actions.legacy_mount_command` chaîne le recensement avec --no-dedup --no-checksafe ; `vigil_census.sh` crée des SQLite horodatés, tables inventory_meta/files/inventory_errors, MIME, tailles, dates, empreintes selon disponibilité, couverture, SHA-256 de la base. Les chemins absolus et plusieurs colonnes d’identité de support/partition vides ou génériques ne suffisent pas à lier durablement chaque fichier à une source. `storage.case_manager_artifacts` choisit l’index le plus récent par mtime ; ne pas assimiler cela à une preuve d’identité.
- [x] Entropie : `vigil_entropy.sh` utilise ratio Zstandard (seuil historique 9800/10000, comparaison >), pas Shannon ; `vigil_format_audit.py` fournit Shannon échantillonné (4 Mio) et signature/scan binwalk borné. Distinguer méthodes, unités, paramètres et couverture ; ne pas inférer chiffrement ou malware d’une valeur élevée. Conserver données historiques sans les renommer en Shannon.
- [x] Cartographie initiale du retrait TUI : `vigil/tui*.py`, workspace.tcss, pyproject.toml (textual, vigil-tui, CSS), cli.py, interactive_shell.py, session.py, external_terminal.py, external_operation.py, scripts/dev/workspace.py, uninstall.sh, CI antivirus et tests/documentation. Certaines branches de session/terminal sont partagées (notamment récupération) ; ne pas les supprimer mécaniquement.
- [x] Compléter la revue exhaustive des dépendances, écritures, droits, sorties et tests de chaque moteur, des consommateurs de l’index et de l’import/export ; vérifier les cas limites (fichiers non lisibles, caractères spéciaux, archives, annulation et changement de support). Complété en R1.3.
- [x] Valider le contrat technique proposé : source et instantané d’index explicites, identité fichier relative à la source, exécution de workflow/étape, observations structurées, qualification humaine séparée, couverture et erreurs, résultats historiques et export versionné. Réutiliser `inspection.open_evidence_path`, `device_manager.verify_resource` et les mécanismes d’intégrité/custody existants ; ne jamais rouvrir aveuglément un chemin historique.

#### R1.2 — Audit complémentaire et proposition de contrats (8 décembre 2026)

- [x] Dépendances graphiques examinées : render_session.py, terminal_panels.py et progress.py utilisent Rich, usb_workflow.py orchestre les événements, runner.py utilise PTY ; desktop.py utilise Qt et tui.py Textual/Rich. Aucun import Textual direct observé dans les principaux composants du rendu commun. Les chemins external_operation.py, external_terminal.py, session.py et les modes embarqués restent partagés ; retrait Textual reporté intégralement en fin de projet.
- [x] Revue ciblée des risques historiques : scripts d’analyse traversant les montages vérifiés (vigil_case_analysis.sh, find -xdev), mais reparcourant les fichiers par moteur ; données TSV et décodage avec remplacement exposés aux noms contenant tabulations, retours ligne et octets non UTF-8 ; erreurs de lecture et de publication parfois masquées ; copies facultatives par basename avec risque de collision. Aucun exploit ni échec matériel reproduit.
- [x] Index : montage automatique --no-dedup --no-checksafe ; census ne calcule content_hash que si do_dedup est actif. Ne pas supposer que l’empreinte de référence au montage est dans l’index. Revoir chemin absolu, identité source/partition, index vide, dates sans précision complète et sélection par mtime ; réutiliser device_manager.verify_resource, device_lease et inspection.open_evidence_path.
- [x] Formats : entropy_score renvoie 0.0 en cas d’erreur et compression_ratio 1.0 ; binwalk_scan peut marquer disponible malgré un code non nul ; cibles absentes ignorées, limite max-files par défaut 500, chemin absolu d’index rouvert sans liaison explicite à un instantané de source. À caractériser par fixtures, ne pas qualifier erreur comme absence d’anomalie. Gros fichiers : le test d’octets nuls ne mesure pas l’allocation de blocs d’un fichier sparse ; distinguer contenu nul et allocation creuse.
- [x] GUI : run_selected_analysis lance un module individuel, open_analysis_results ouvre le dossier analyses, query_index accepte un index sélectionné manuellement. Adapters et external_terminal possèdent des identifiants d’exécution distincts ; les relier au futur workflow et aux étapes sans perdre les journaux historiques.
- [x] Contrat proposé à formaliser : Source, IndexSnapshot, IndexedFile, Workflow, WorkflowRun, EngineRun, Finding ; réutiliser Evidence/Audit existants. Un résultat référence l’exécution moteur et l’instantané, éventuellement le fichier et son empreinte vérifiée, une méthode/version/paramètres, mesure et unité, gravité technique, couverture, diagnostics. Qualification analyste séparée, historisée et auditée. Identité stable source + partition + chemin relatif préservant les octets, jamais chemin de montage seul. Historique importé sans relire un support absent ; remappage explicite des identifiants lors des conflits d’import.
- [x] États spécifiés en R1.3 : exécution en attente/en cours/terminée/partielle/échouée/annulée/interrompue ; couverture indépendante du verdict (conserver les cinq verdicts antivirus) ; fichier analysé/ignoré/inaccessible/non applicable ; erreur distincte d’une mesure zéro. Résultats finalisés non écrasés, qualification via événements, état d’exécution et publication transactionnels.
- [x] Définir fixtures et critères d’acceptation : support remplacé, montage RO absent, sources identiques/clonées, fichiers aux noms atypiques, index vide/partiel, absence d’empreinte, erreurs outil, annulation et panne, réimport avec collision d’IDs, export et régénération sans source. Limites de ressources et confinement des parseurs hors réseau. Voir les critères détaillés et les validations locales en R1.3.
- [x] Décisions techniques formalisées en R1.3. Les résultats d’audit statique et les caractérisations reproductibles ont des périmètres distincts.

#### R1.3 — Cartographie et contrats v1 (8 décembre 2026)

Les manifestes (schéma/API 1) décrivent le lancement historique, avec des dépendances incomplètes pour les capacités d’analyse. En affaire, le Device Manager et le garde Bash vérifient le contexte des montages. Les scripts écrivent leurs temporaires, résultats et copies éventuelles dans les destinations prévues. Le montage et le démontage suivent le parcours privilégié séparé, avec contrôle d’intégrité rapide ou complet. Aucun analyseur ne doit hériter de ce privilège.

| Entrée historique | Dépendances et capacités effectives | Cible |
| --- | --- | --- |
| archives | file/find/stat, 7za facultatif pour protection | Réutiliser la classification et la sonde, distinguer protection et erreur |
| crypto | file/find/stat, 7za facultatif, repli MIME | Mutualiser la sonde d’archives et conserver le périmètre documentaire |
| audio | file/find, ffprobe facultatif pour durée/débit | Moteur multimédia et couverture par propriété |
| videos | file/find, ffprobe facultatif pour durée/résolution | Mutualiser la sonde audio/vidéo |
| images | file/find, exiftool facultatif, détection faciale optionnelle | Moteur multimédia et capacité locale de détection facultative |
| office | file/find/stat, sélection MIME/extensions | Moteur documentaire, conserver le typage et les enrichissements AV |
| bigfiles | file/find/stat et filtrage des octets nuls | Filtre indexé par taille, séparer contenu nul et allocation |
| census | file/find GNU, Python/SQLite, checksafe et déduplication facultatifs | Service au montage, préserver diagnostics et couverture |
| entropy | file/find/stat et zstd pour le ratio historique | Shannon indépendant et composable, ratio historique identifié |
| clamav | clamscan et signatures locales, Python, YARA et enrichissements | Adapter l’orchestrateur, préserver profils, verdicts et limites |
| audit de formats | Python, index, signatures locales, Shannon/zlib et binwalk facultatif | Réutiliser les calculs, modifier les contrats d’erreur et d’ouverture |
| visages | facedetect ou Python/OpenCV, JSON et copie optionnelle | Capacité multimédia facultative et locale |

- Les parcours historiques d’analyse produisent généralement TSV, JSON et PDF. Qt passe par les actions rapides, les adaptateurs et les terminaux externes. La CLI expose le catalogue et les analyses, le shell réutilise ses parcours. Conserver les logs, codes de sortie, événements Rich et la récupération commune. Raccorder le navigateur de fichiers et les requêtes d’index via une référence d’instantané.
- storage.database contrôle application_id, active les clés étrangères, prend un verrou d’écriture et migre les versions 1 à 5 vers 6 avant la transaction métier. Les preuves conservent taille, SHA-256 et copies probatoires distinctes. La copie vérifie l’identité du descripteur autour de la lecture. reporting publie preuves et audit et recense les PDF. case_export et case_import transportent l’historique, les copies et résultats avec sommes de contrôle, budgets, staging, remappages et provenance. Le lecteur garde les archives v2/v3.
- Antivirus : conserver le verrou des signatures ClamAV, les signatures et le cache de règles YARA vérifiés, la corrélation, les enrichissements statiques Office/PDF/LNK et la qualification. Les analyses utilisent la préparation hors ligne ; la maintenance en ligne reste volontaire et séparée. Réutiliser antivirus_reports et la composition PDF localisée.
- Les cinq workflows CI couvrent antivirus, shell, CLI, localisation et documentation. Les fixtures existantes couvrent notamment le montage vérifié simulé, le verrou, le recensement partiel, les collisions, les quotas et les échecs de publication d’archive. Les caractérisations reproduisent la perte de tabulation, saut de ligne et octet non UTF-8 dans le recensement, la confusion entre mesure nulle et erreur de lecture dans l’audit de formats et l’état disponible rendu après une sortie binwalk non nulle. L’amalgame contenu nul/allocation et la sortie sans index d’un recensement vide nominal sont établis par lecture du code.

- Validation locale sur base 120f78a : 390 tests exécutés, 383 réussis, 5 échecs, 2 erreurs, aucun ignoré, puis 6 tests ciblés réussis incluant la caractérisation supplémentaire des noms. Le journal tests.txt distingue les anomalies et les limites. CI et recette physique non confirmées.

##### Identité et provenance

- **Source** : UUID local à l’affaire, type (bloc, image ou copie probatoire), observations horodatées et état de confiance. Conserver identifiants matériels observables, taille, table de partitions et empreintes disponibles avec méthode et couverture. Les UUID filesystem, numéros de série, empreintes partielles, chemins et numéros de montage peuvent être dupliqués ou réutilisés. Deux supports clonés conservent deux identités d’enregistrement. Si la continuité d’identité est douteuse, refuser la réouverture et exiger une liaison explicitement auditée ou un nouvel enregistrement.
- **Partition** : identifiant local à la source, index de table, plage en octets, UUID éventuel et type de filesystem observé. Numéro de montage et couple major:minor servent au contrôle de session. Pour une image, exiger une attestation du lien fichier/bloc avant d’autoriser sa lecture montée.
- **IndexSnapshot** : UUID, affaire, source, horodatage, version de format, périmètre, digest de l’artefact, partitions, couverture et diagnostics. Capturer l’identité au montage et publier explicitement l’instantané. Les anciens index choisis par date restent historiques tant que leur provenance est ambiguë. Un inventaire vide valide possède un instantané à zéro élément, distinct d’un échec ou d’une couverture partielle.
- **IndexedFile** : instantané + partition + chemin relatif Linux conservé octet pour octet (BLOB SQLite, Base64 à l’export JSON), avec taille, dates, MIME et statut observés. Refuser chemins absolus, NUL, composants vides ou de remontée. Exposer un affichage échappé. Comparer les fichiers entre instantanés par source, partition, chemin et empreintes disponibles, avec le niveau de confiance. Un autre support au même point de montage ne résout jamais les fichiers de l’instantané précédent.

##### Exécution et résultats

- **Workflow** : identifiant et révision immuable, paramètres typés/versionnés, étapes avec identifiants locaux, contrats moteur explicites et graphe validé sans cycle. **WorkflowRun** : UUID, affaire et analyste, révision figée, sélection matérialisée (support, dossier, fichiers ou preuves), références d’instantanés, horodatages et état. **EngineRun** : exécution d’une étape de la même affaire, moteur/version/API, paramètres effectifs, version des binaires et signatures, capacités, dépendances, limites et diagnostics.
- Entrées moteur : références résolues dans l’affaire, accès par descripteur de lecture fourni par le Core et paramètres validés. Sous bail partagé, vérifier l’identité du support et du bloc avant lecture, puis le numéro courant et le RO du montage via inspection.open_evidence_path. Pour une copie de preuve, contrôler le SHA-256 attendu. Un changement, démontage ou fichier inaccessible produit un diagnostic.
- **Finding** : version, exécution moteur, instantané et fichier lorsque pertinent, méthode/version/unité, valeur typée, couverture, empreinte éventuelle, gravité technique, diagnostics et artefacts. Distinguer measured (0 autorisé), no_detection (domaine et couverture connus), not_applicable, inaccessible, incomplete et error. Une information indisponible est représentée sans valeur. La qualification est un événement séparé et audité avec analyste, date, décision, motif et lien éventuel à la preuve. Réutiliser le service actuel d’enregistrement de preuve.
- États : queued, running, completed, partial, failed, cancelled, interrupted. Compter séparément sélectionnés, tentés, réussis, non applicables, ignorés et inaccessibles. Publier octets analysés et bornes. Progression déterminée uniquement pour un total connu. Annulation coopérative entre fichiers/blocs, puis arrêt du groupe de processus pour un outil externe, avec conservation des résultats validés. Un propriétaire d’exécution disparu laisse un état interrompu ; une tentative suivante reçoit un nouvel identifiant lié au précédent.
- Pilote Shannon en bits/octet, histogramme de 256 compteurs calculé en flux, complet ou préfixe échantillonné avec décalage, plafond et octets effectivement lus. Fichier vide non applicable, contenu constant non vide de valeur 0. Une mesure élevée seule ne qualifie ni chiffrement ni malveillance. Identifier séparément ratios Zstandard et zlib historiques.

##### Persistance et recette

- Migration additive et transactionnelle à partir de v6. Clés étrangères composées avec l’affaire lorsque nécessaire. Publier état et résultats associés dans la même transaction. Artefacts volumineux par références relatives immuables, taille et SHA-256, staging borné et publication contrôlée. Retour arrière par restauration d’une sauvegarde SQLite vérifiée antérieure à la migration, avec conservation de l’état migré pour préserver les nouvelles données.
- Calculer SHA-256 à la demande depuis le descripteur validé, contrôler l’identité avant/après, noter méthode, octets et couverture. Réutiliser une empreinte complète établie pour ce fichier/instantané avec continuité vérifiée. Préserver séparément les références d’intégrité du montage et les empreintes des preuves.
- Les rapports lisent la base et ses artefacts conservés, avec indisponibilités explicites. Le futur format d’archive valide et remappe tout le graphe (sources, partitions, index, fichiers, exécutions, qualifications, preuves), en conservant les identifiants d’origine dans la provenance. Préserver le lecteur v2/v3 et refuser un export complet qui omettrait des résultats.
- Analyseurs externes sans privilège et sans réseau, sans accès direct aux sorties finales ni exécution des sujets. Encadrer temps, mémoire, taille de sortie, volume lu et profondeur/nombre d’entrées d’archives. Enregistrer les limites atteintes et les capacités indisponibles.
- Recette R2 : migration de fixtures v6 et antérieures avec vérification ligne à ligne, rollback, rejet des relations inter-affaires, noms atypiques réversibles, vide/partiel, absence d’empreinte, source remplacée/clonée/ambiguë et preuve historique hors ligne. Recette R3 : sélection depuis l’index, dépendance absente, contrôle RO, interruption et annulation injectées, résultat partiel et qualification auditée, PDF hors ligne. Recette R4–R6 : parité moteur par moteur, budgets de parseurs, archives synthétiques volumineuses/malformées, collisions à l’import et rapports régénérables après réimport. Les recettes physiques et UX sont consignées à part.

### R2 — Socle Core et résultats

- [x] Première migration additive v7 : tables des sources, partitions, instantanés et fichiers ; intégrité des références par affaire et source, chemins relatifs en octets, migration v6 et retour arrière sur panne SQL injectée. Tests locaux sur fixtures v1, v2 et v6.
- [x] Le recensement nominal vide passe par la publication SQLite commune et fournit un index complet de zéro fichier avec SHA-256. La fixture utilise un point de montage simulé ; le recensement partiel sans fichier conserve ses diagnostics.
- Validation locale R2 : suite globale 387 réussis sur 394, mêmes 5 échecs et 2 erreurs que R1, aucun ignoré. La fixture supplémentaire avec recensement vide réussit dans la suite ciblée. Le journal tests.txt consigne les conditions et résultats ; CI et recette physique distinctes.
- CI : le job antivirus R1 a reproduit une assertion obsolète sur le mode d’intégrité automatique. Le test exige désormais le mode complet déjà en vigueur ; ajout des suites de migration et de caractérisation au job. Les 25 tests ciblés correspondants réussissent localement.
- [x] Transport du recensement en champs séparés par NUL et colonne SQLite path_bytes. La détection MIME associe les résultats aux chemins bruts. Le TSV de consultation conserve son format et signale les chemins incompatibles. Tests sur Unicode, tabulation, saut de ligne et octet non UTF-8.
- [x] Le recensement chaîné conserve le verrou du montage. Le garde relève les identifiants de montage et de disque et revérifie le contexte au moment de publier. Le Core enregistre sources, partitions, instantanés, fichiers et audit dans une transaction sans second parcours du support. L’inventaire SQLite conserve le contexte et son SHA-256 est lié à l’audit. Un nouveau relevé reçoit de nouveaux identifiants de source tant que la continuité d’identité n’est pas établie.
- Validation locale de la publication : 392 réussis sur 398, 4 échecs et 2 erreurs déjà observés avant ce lot, aucun ignoré. Tests ciblés sur remplacement simulé, refus d’un alias de partition, rollback et purge isolée. Les jobs antivirus et localisation sont verts sur 9952bd5. Recette du montage physique ouverte.
- [x] Requêtes Core et consultation CLI hors montage via `vigil cases snapshots CASE_ID` et `vigil cases index-files CASE_ID SOURCE_ID SNAPSHOT_ID`. Pagination, contrôle de l’affaire, chemin d’affichage échappé et octets exacts en Base64 dans le JSON.
- CI de la publication sur 94e2b7e : jobs antivirus, localisation, CLI et shell réussis.
- [x] Export et réimport des inventaires en archive v4. L’archive valide les références et les chemins en octets, restaure le graphe sous l’affaire cible dans la transaction d’import et conserve les identifiants locaux au graphe. Les collisions d’identifiant d’affaire sont remappées ; l’audit d’origine conserve sa provenance. Les exports sans inventaire restent en v3 et les archives v2/v3 restent lisibles. Le graphe est couvert par le SHA-256 du manifeste et partage sa limite de 32 Mio.
- Validation du transfert sur 93b6bd7 : 26 tests ciblés réussis et 396 réussis sur 401 dans la suite locale complète. Les cinq anomalies restantes étaient déjà présentes. Test reproductible sans support avec la suite test_case_import.py.
- [x] Migration additive v8 et persistance transactionnelle du pilote. Les constats référencent l’affaire, la source, l’instantané, la partition et le fichier. Les qualifications sont historisées dans l’audit et peuvent référencer une preuve de l’affaire. La v5 d’archive transporte exécutions et constats, remappe les références de preuves à l’import et préserve le lecteur v2 à v4.
- [x] Lecture des résultats, filtre par chemin ou état et qualification depuis les analyses et l’explorateur Qt. Les commandes CLI consultation, qualification et PDF fonctionnent après démontage ou réimport.
- [x] Sur fixtures, vérifier les migrations, l’isolation, l’annulation sans perte des constats déjà validés, l’intégrité des références d’archive, l’absence d’ouverture du fichier sur montage remplacé et la conservation des octets sources.
- [x] Recette utilisateur R2 partielle, Parrot OS, noyau `7.0.9+parrot7-amd64`, commit `de2204c`, 9 décembre 2026 : démarrage après migration v8, anciennes affaires, création/ouverture, montage rapide, RO, recensement, explorateur et filtres de taille validés (8/9).
- [ ] Montage et recensement d’un support vide : non validé, aucun échec déclaré.
- [x] Ouverture externe dans l’application système : anomalie signalée hors des 9 cases. Le parcours était identique à main ; correctif `945e37b` pour les bits d’exécution synthétiques FAT/exFAT sur montage RO/noexec vérifié et transmission du chemin absolu de la copie à xdg-open. La copie 0400 et les refus de types/contenus exécutables sont conservés. Tests ciblés ajoutés `fb33c94` ; exécution et recette réelle à confirmer. Cause exacte sur le poste non établie. Recette `2696de9` : refus PDF/TXT/DOCX au contrôle des permissions, avant xdg-open ; 0/7 validé, autres contrôles non confirmés. Correctif `f38e8d4` : contrôle indépendant du système de fichiers, uniquement depuis un descripteur issu du garde de montage RO avec noexec effectif ; conserver le refus des permissions d’exécution locales, des fichiers spéciaux et des signatures/extensions exécutables, copie 0400. Tests `53833fd` et intégration CI `9da3290`, exécution non confirmée. Recette complémentaire ouverte. Recette 7c20f03 : TXT/PDF/DOCX/image, double-clic et clic droit validés (6/8) ; refus EXE et support vide non testés.
- [ ] Recette sur affaires et matériels réels. Vérifier remplacement, débranchement, support cloné et réouverture. Les inventaires v7 et les archives restent consultables ; un nouveau recensement est requis pour obtenir une liaison locale utilisable par le pilote. La lecture active exige l’identifiant de montage non réutilisable fourni par Linux 6.8+.

- [ ] Recette de sécurité : refus d’ouverture EXE, non validé sur 7c20f03.

### R3 — Orchestration et première tranche verticale

- [x] Workflow d’entropie Shannon v1 depuis l’inventaire. Périmètres instantané, partition, dossier ou chemins explicites, mesure par préfixe ou fichier entier. Validation du montage, bail partagé, progression en nombre de fichiers, annulation, résultats partiels, reprise d’une exécution abandonnée via `recover-run` et journalisation. Le pilote ne nécessite aucun moteur externe ; le PDF utilise ReportLab.
- [x] Parcours automatisé complet de l’inventaire au PDF, de la qualification à l’archive et au réimport. Une archive n’établit aucune nouvelle liaison de lecture avec le support. Tests sous fixture et vérification de disponibilité de l’identifiant de montage du noyau Cloud.
- Validation du lot sur 37afbcf : 404 réussis sur 408, quatre anomalies préexistantes, aucun ignoré. Jobs antivirus et localisation réussis sur fbbbc05, CLI et shell réussis sur 37afbcf.
- [x] Sélection directe des copies probatoires avec `vigil analysis entropy-evidence CASE_ID EVIDENCE_ID ... --operator NOM` et le bouton Qt « Entropie de la copie ». Mesurer depuis le descripteur utilisé pour vérifier le SHA-256 intégral, même en mode préfixe. Conserver le SHA-256 de référence dans le résultat et l’archive. Limite de 64 copies par exécution.
- Validation des copies probatoires sur 9bc4c74 : workflows 8/8, lancement Qt vérifié hors écran, SHA-256 présent dans le PDF et jobs antivirus, shell et CLI réussis.
- [x] Plan ordonné sur inventaire pour le pilote Shannon, avec révision figée, références aux exécutions et états audités.
- [ ] Recetter le pilote avec l’utilisateur sur support réel avant généralisation. Le pilote a un plafond de 10 000 fichiers par exécution, 256 chemins explicites et 64 Mio par préfixe ; le fichier entier se demande explicitement.
- [ ] Intégrer ensuite l’antivirus existant sans régression de ses profils, verdicts, montages et rapports ; conserver les parcours historiques jusqu’à parité.

Rejouer les tests du pilote avec `python -m unittest discover -s tests -p test_workflows.py -v`.
Sur un support réel monté via Vigil, utiliser `vigil cases snapshots CASE_ID` puis
`vigil analysis entropy CASE_ID SOURCE_ID SNAPSHOT_ID --operator NOM`.
Consulter avec `vigil analysis show-run CASE_ID RUN_ID` et générer un PDF
avec `vigil analysis report-run CASE_ID RUN_ID DOSSIER`.

### R4 — Migration des moteurs historiques

- [x] Filtrer les fichiers inventoriés par taille inclusive, dans l’explorateur Qt et avec les options CLI `cases index-files --min-size/--max-size`.
- [ ] Mutualiser cryptographie, archives, formats, documents et multimédia ; conserver l’entropie utilisable seule ou composée.
- [ ] Retirer les seuls points d’entrée de recensement devenus redondants après validation de la couverture, sans supprimer l’indexation ni les données historiques.
- [ ] Recette de chaque moteur, puis workflows prédéfinis ; aucun retrait avant remplacement testé.

### R5 — Workflows personnalisables et UX

- **Priorité immédiate avant les autres moteurs (décision utilisateur du 9 décembre)** : configuration globale des workflows (création, consultation, modification/révisions, import/export), exécution dans Affaire en cours > Workflows et PDF consolidé unique par plan. Conserver les anciens parcours en transition. Première livraison : catalogue global local, révision figée dans l’audit de l’affaire, interface Qt et PDF de plan. Seul Shannon est disponible dans les nouveaux workflows ; les autres moteurs restent différés jusqu’à recette de cette UX.
- [ ] Recette utilisateur de la configuration globale, lancement depuis plusieurs affaires et PDF consolidé ; vérifier la conservation des anciens plans et les états partiels. Tests automatisés ajoutés, exécution à confirmer.


- [x] Premier parcours Qt/CLI de plans versionnés et portables, avec édition JSON, sélection de l’inventaire au lancement, périmètre par dossier, ordre des étapes Shannon et taille de préfixe. Import/export JSON et conservation des révisions dans l’archive de l’affaire. Les moteurs non intégrés sont refusés.
- [ ] Étendre l’éditeur aux autres moteurs et dépendances une fois leurs intégrations validées.
- [x] Plans, résultats et PDF du pilote accessibles depuis l’affaire Qt, et accès CLI sur le même Core. L’activation d’un plan laisse chaque étape consultable dans les résultats et le lien plan–étape dans l’audit.
- [ ] Recetter le parcours sur poste réel et étendre les vues aux moteurs intégrés en R4.
- Validation sur 20a66ec : 10 tests workflows, 17 tests CLI, 10 tests d’import, contrôles Qt hors écran et trois jobs CI réussis.

Le schéma JSON v1 expose `version`, `name`, `directory` (relatif ou `null`)
et une liste ordonnée `steps` composée d’objets `engine` et `sample_bytes`.
Utiliser `vigil analysis import-preset`, `export-preset`, `presets` et `run-preset`
ou le dialogue Qt « Plans de workflow ». Les rapports restent accessibles depuis les résultats. Les anciennes révisions restent sélectionnables dans Qt et via `analysis presets --all-revisions`.

### R6 — Rapports consolidés

- [x] Générer les PDF du workflow Shannon, la fiche de preuve et le rapport d’affaire depuis l’état persisté, sans rouvrir les sources. Provenance, couverture, tailles, empreintes, diagnostics, qualifications et journal. CLI `reports case-pdf`, avec `--evidence-id` pour la fiche ; accès Qt dans Rapports PDF et Preuves.
- [ ] Étendre le rapport consolidé aux résultats structurés des autres moteurs dès leur intégration et vérifier la couverture sur des affaires réelles.
- [x] Sur fixtures, exporter et réimporter une affaire, régénérer les PDF hors montage, vérifier la restitution du constat et de l’empreinte, ainsi que l’exclusion d’une preuve non liée dans la fiche. Les tests d’import/export historiques restent dans leurs suites dédiées.

### R7 — Extensions et clôture de la refonte

- [x] Premier lot hors ligne : chronologie des événements persistés par heure enregistrée et recherche d’IOC SHA-256 exacte dans les métadonnées des preuves enregistrées. Les entrées dont l’heure est inexploitable sont conservées en fin de chronologie. CLI `cases timeline` et `cases match-sha256`, accès Qt au journal chronologique.
- [ ] Étendre la chronologie aux traces système et intégrer la récupération et les autres types d’IOC après validation du périmètre et des protections. La recherche SHA-256 actuelle ne lit ni le support ni les fichiers hors preuves enregistrées.
- [ ] Recette transversale Parrot, CI, cohérence GUI/CLI, documentation FR/EN et validation utilisateur de la refonte avant reprise des autres chantiers.

## P0. Clôturer les chantiers en cours (différé hors refonte)

- [ ] Priorité historique (différée) : harmoniser les scripts existants un par un, en commençant par l’acquisition RAW. Intégration de bout en bout livrée : session avant triage, sélections et confirmations, logs, copie/sync/SHA-256/finalisation, avertissement en cas de repli (`4771b9c`, `90ed231`, `b73e62c`, `331f3bb`, `e53d30b`, `37d1e21`). Recette utilisateur du 8 décembre : logo et panneau global visibles, blocage apparent au premier prompt ; descripteur d’événements non transmis au Bash identifié et corrigé (`a8fbdea`), test de transmission ajouté. Nouvelle recette et CI à confirmer. Le triage RAW initial a été retesté par l’utilisateur (quatre contrôles cochés) ; acquisition complète confirmée par l’utilisateur le 8 décembre (commit non précisé). Clonage : migration du parcours complet vers le même moteur livrée (`88fddc5`), confirmation d’écrasement explicite, test de refus avant ouverture bloc ajouté. Recette clonage rapportée : 5 validés, 1 fonctionnel à améliorer (identification des disques), 1 non testé ; identification enrichie modèle/capacité/chemin et titres source/cible sur triage et sélection livrés (`f0cb545`, `388d5cf`, `fad6fc3`). Recette ciblée utilisateur du 8 décembre sur `1ae0e96` : 5/5 contrôles d’identification source/cible validés. Derniers ajustements livrés : confirmation ECRASER seule, suppression du saut de ligne échappé (`f6504d8`), barre de copie verte épaisse (`d7aa754`). Recette utilisateur `6ed1ed2` : 3/3 ajustements validés (ECRASER seul, caractère parasite supprimé, barre verte épaisse). CI à confirmer ; autres Actions rapides à traiter ensuite. Icône USB de mise à jour des signatures livrée (`1985033`).

- [x] Clonage : identification des supports validée sur `1ae0e96` (5/5 : rôles source/cible dans les deux triages et sélections, modèle/capacité/chemin pendant la copie et au bilan).
- [x] Clonage : recette ciblée `6ed1ed2` : confirmation ECRASER seule, absence du caractère parasite et barre verte épaisse validées (3/3).
- [ ] Clonage : recette d’annulation avant écriture et CI encore à confirmer.
- [ ] Acquisition RAW et clonage : suppression de la durée redondante sur la ligne Activité pendant la synchronisation, durée dédiée conservée ; recette ciblée à confirmer.
- [ ] Standard graphique transversal : barre verte épaisse partagée pour toutes les progressions mesurables du moteur terminal, transferts et triage (`31be99a`, `7acf889`, `483075c`, `daa9625`), tests adaptés (`1915467`, `a227e86`). Vérifier les scripts historiques au fil de leur migration. Aucune progression fictive pour les activités indéterminées.

- [ ] Recette transversale des barres, version de référence `25b9bee` : interface de recette renseignée avant demande de migration AV ; détection USB, montage/démontage SHA-256, recensement, copie RAW, vérification RAW et clonage, ClamAV et contrôles mesurables marqués OK. Montage SHA-256 : absence de barre appréciée, ne pas en ajouter artificiellement. La case de synchronisation commune RAW/clonage et la copie clonage ne permettent pas de conclure à deux nouvelles validations indépendantes ; conserver les validations précédentes.
- [x] Scan antivirus Standard/Approfondi : migration graphique livrée dans l’orchestrateur et le moteur partagé. Une session, onze étapes (triage/montage 1–6, préparation ClamAV 7, scan 8, contrôles et YARA 9, démontage 10, PDF 11), prompts et logs, barre commune, verdict/couverture issus des métadonnées existantes, conservation des montages en mode mounted-only, repli compact si terminal trop petit. Références `0c9669f`, `9628698`, `481396d`, `4cb01b0`, `606525e`, `02817d1` ; tests synthétiques ajoutés `b06ce82`. Aucun changement volontaire des moteurs, des deux profils, des cinq verdicts, de la politique RO ou du PDF. Recette Parrot OS du 8 décembre sur `b02b3cf` : 20 validés, 1 fonctionnel à améliorer, 0 anomalie, 0 non testé. Standard, Approfondi, affaire montée conservée et verdicts validés. Exécution CI distincte à confirmer ; mises à jour ClamAV hors de ce lot.
- [x] Derniers ajustements AV : cadre moteur/signatures au-dessus de la progression (`5cdff52`), SHA-256 complet obligatoire pour montage automatique et vérification au démontage (`8779ff0`, `e24040d`). Montage manuel rapide conservé ; scan mounted-only sans nouveau montage ni démontage, pas de référence antérieure inventée. Recette Parrot OS du 8 décembre sur `f4da99d` : trois contrôles cochés par l’utilisateur, quatrième non coché mais confirmé par le journal (étape 06 OK, référence complète et vérification conforme sur 214 fichiers, démontage sans erreur). Scan Approfondi : 11/11 étapes traitées en 73 s, 6 menaces, 19 suspects, 1 archive chiffrée non inspectée, 1 concordance inter-moteurs, couverture limitée, verdict infecté préservé, PDF produit, code 2 ; étapes 09 et 11 partielles, pas d’échec d’intégrité. CI distincte encore à confirmer.

- [x] Acquisition RAW : validation complète déclarée par l’utilisateur le 8 décembre 2026 ; commit exact et CI non précisés.
- [x] Mises à jour ClamAV en ligne et USB : migration des lanceurs GUI/TUI vers le moteur commun, cinq étapes en ligne et dix étapes USB, confirmation d’import intégrée, bilan versions avant/après, libération du support dans le nettoyage existant. Références `002f6ee`, `6d0a9b2`, `c85b52c`. Recette Parrot OS `a810a2f` : mise à jour en ligne 6/6 validée. USB : cases non testées dans le formulaire, journal attestant montage RO, recherche, vérification officielle des trois CVD, refus de rétrogradation main 62 < 63 et démontage sans erreur. Installation, confirmation et annulation volontaire non testées lors de cette première recette. Bilan du refus enrichi et installation marquée ignorée (`2b03101`), nettoyage et libération explicités (`94ee278`). Recette ciblée `4b3d2b7` : aucun des cinq contrôles coché ; demande de placer le motif après la liste des étapes. Ordre du bilan commun modifié (`75c10e6`) ; recette `dbbae0c` : confirmation, installation, annulation volontaire et libération USB validées (4/6) ; motif après étapes et restauration non cochés. Chronomètre global rafraîchi indépendamment des événements chaque seconde (`ab3f91f`) ; recette finale Parrot OS `ab1e342` : 11/11 validés, aucune anomalie ni amélioration demandée. Import USB sur base locale vide (4/4), mise à jour Internet et actualisation des versions (3/3), nouvelle importation USB avec refus de rétrogradation, motif après étapes, conservation des bases récentes et libération du support (4/4). Chronomètre dynamique validé sur les deux parcours. CI distincte encore à confirmer ; protection anti-rétrogradation inchangée. Entrée historique autonome refresh à vérifier séparément.

- [x] Maintenance YARA : harmonisation de la console Qt existante uniquement, logs numérotés et gris, avancement commun en cinq étapes (préparation/validation, compilation Standard, compilation Approfondi, vérification caches, finalisation), chronomètre à 1 s, bilan après étapes avec compteurs et motif d’échec. Références `3954127`, `e2241c4`, `f44e1d5`. Catalogue, transactions, compilation et contrôles inchangés. Recette GUI Parrot OS `1ee0de1` : affichage 5/5 validé (logs, panneau, chronomètre, bilan, copie), opérations 3/7 validées (recompilation, désactivation, réactivation). 8/12 au total, 0 anomalie, 0 amélioration ; CI distincte non confirmée. TUI/CLI hors de ce lot.
- [ ] Recette fonctionnelle YARA restante : import personnalisé, suppression, restauration et purge des anciennes collections (4 non testés sur `1ee0de1`).

- [x] Ouverture et fermeture de Vigil : activation USB raccordée au lanceur commun après autorisation sudo, trois étapes et bilan ; fermeture : restitution structurée des contrôles enregistrés en cinq étapes avec détails après la liste, durée réelle de session conservée. Références `3200e4b`, `fb52625`, `0be9081`, `2708667`. Recettes nominales Parrot validées (ouverture `03a3b7d` 11/11, fermeture `9b60eef` 7/7), CI à confirmer. Les protections, le superviseur, la restauration et les rapports JSON restent inchangés ; attente de fermeture et récupération exceptionnelle à qualifier séparément.
- [x] Fermeture de Vigil : recette Parrot OS `9b60eef`, 7/7 validés (bilan, montages, restitution USB, états, informations après étapes, rapport et Entrée). Aucun changement de code de fermeture dans ce lot.
- [x] Ouverture de Vigil : recette `9b60eef` : sudo validé, six contrôles à améliorer car la fenêtre se ferme avant lecture ; activation effective non confirmée dans cette recette. Correctifs : choix FR/EN dans le dialogue opérateur et transmission explicite au terminal (`83ddd80`), attente Entrée après résultat et messages localisés (`19f7020`). Recette finale Parrot OS `03a3b7d` : 11/11 validés, notamment choix FR/EN, activation effective, logo, logs, chronomètre, bilan et attente Entrée ; CI distincte non confirmée.
- [x] Finition du dialogue initial : maquette universelle approuvée par l’utilisateur, titre `Vigil — Session`, libellés `Analyst` et `Lang` alignés, choix `FR — Français` / `EN — English`, bouton `+` compact (retour `−`), boutons `OK` et `Cancel` communs FR/EN. Livré `ddcbadc` (succède à `a910425`) ; contrôle visuel validé 7/7 sur `ae11145` le 8 décembre (Parrot OS) ; CI à confirmer.
- [x] GUI Qt, ergonomie affaire et analystes : décision utilisateur du 8 décembre. Gestion de l’affaire en deux colonnes (actions à gauche, informations à droite), import/export côte à côte avec cartes descriptives réutilisant ActionCard. Bouton analyste dans le bandeau, sélecteur commun avec recherche et liste triée au démarrage et en session, création via +, changement refusé si affaire active ou opération suivie en cours. Sélection interne et attribution existantes préservées. Livré `ad45d59`, `3e602ce`, tests structure et garde adaptés `09a5999`. Recette Parrot OS `3bbc9d3` : 14/15 validés (gestion 3/4, sélection 5/5, changement 6/6), actions import/export non testées. Demande : réduire la largeur et retirer l’import Vigil 1.0. Correctifs `06616d6`, `0ba1e85` : cartes limitées à 360 px chacune et import archive direct ; retrait des points d’entrée historiques CLI/TUI (`bfd8789`, `702992e`), tests Qt adaptés `2dece21`. Recette ciblée Parrot OS `b3654e7` : 5/5 validés (largeur, absence import historique, export complet, réimport archive 2.0, export audit). CI distincte à confirmer.
- [x] Simplification GUI demandée après recette : une seule carte `Import / Export` de largeur maximale 360 px, deux actions descriptives Importer/Exporter (archive complète), retrait du bouton d’export audit séparé. Livré `7613ed0`, assertions adaptées `9aa62ea`. Journal interne, contenu d’audit des archives, service Core et commande CLI d’audit conservés. Recette Parrot OS `ae11145` : 6/7 validés, description Exporter tronquée ; import et export effectifs validés. Correctif de lisibilité validé sur `e04651d` (2/2 FR/EN) ; recette utilisateur clôturée, CI à confirmer.
- [x] Correctif UX Import / Export : rendre la description du bouton Exporter intégralement lisible dans la carte compacte, sans réintroduire l’export audit séparé ; recette FR/EN validée. Livré `fe8bc95` : description raccourcie FR/EN, périmètre de l’archive inchangé ; assertion `54ffd355`. Recette Parrot OS `e04651d` : 2/2 validés ; CI distincte à confirmer.
- [x] Correctif UX Session : appliquer automatiquement la langue sélectionnée dès le changement FR/EN, sans attendre la validation de la session ; vérifier le dialogue et la propagation de la langue au lancement, en conservant la sélection analyste. Livré `fe8bc95` : changement immédiat de la langue, traduction des champs et infobulles, synchronisation des boutons de langue ; test `54ffd355`. Recette Parrot OS `e04651d` : 4/4 validés (application immédiate, textes et infobulles, analyste conservé, langue au lancement) ; CI distincte à confirmer.
- [ ] Décision utilisateur : abandon de l’import des dossiers de projets Vigil 1.0, remplacé par le seul import public des archives Vigil 2.0. Les données existantes, schémas, chemins internes legacy-custody et lecture des archives contenant des fichiers historiques sont conservés pour ne pas casser les affaires actuelles. Retrait des points d’entrée livré ; import historique absent du gestionnaire Qt et export/import 2.0 validés sur `b3654e7`. Références résiduelles et CI à vérifier.
- [ ] Refonte des modules d’analyse : voir exclusivement le chantier prioritaire R1–R7 ci-dessus ; architecture générale approuvée le 8 décembre 2026, détail des contrats à valider.

### Priorité et recette Parrot native — 8 décembre 2026

Priorité historique (désormais différée hors refonte) : stabiliser les scripts existants et uniformiser leur rendu via le moteur commun avant les nouveaux modules. Voir AGENTS.md. Recette sur `83613fe` : 5 validés, 1 fonctionnel avec amélioration souhaitée, 1 anomalie fonctionnelle, 6 non testés.

- [x] Montage investigation complet, démontage complet, montage rapide, démontage rapide, recensement automatique : cinq parcours validés (fonctionnement et rendu).
- [x] Triage : ordre des informations, prompt jaune et curseur au niveau de la saisie validés.
- [ ] Triage : mettre davantage en valeur capacité, nom de volume et type de partition ; sélection multiple et annulation non confirmées dans cette recette.
- [x] Montage /stockage : correctif de saisie validé sur Parrot natif le 8 décembre 2026, version de référence `8c1c173` (commit local non relevé). Les quatre essais ciblés sont réussis : saisie visible, R/Q et Retour arrière, confirmation OUI/YES et refus, montage RW et bilan. Correctifs `0e9d7ae`, `f43aa44`, `bede072`, `ca16ecd` ; test synthétique ajouté `6174fc7`, résultat CI distinct à confirmer.
- [x] Démontage /stockage : recette utilisateur sur Parrot natif `8c1c173`, avancement, logs, bilan, sortie 0 et absence de montage résiduel validés.
- [x] Sélecteur Textual : premier clic, double-clic, clavier, stabilité et petit terminal validés sur `8c1c173` ; rendu des scripts dans la TUI à améliorer, proposition à soumettre avant modification.
- [ ] Inspection RAW : recette reportée après réorganisation GUI. Recensement manuel reporté avec les modules d’analyse.
- [ ] GUI Qt : onglet Affaire centralisant choix/création/fermeture/import/export, séparation des contenus de l’affaire et supports RO, choix exclusif USB/image et format RAW (`aa9783d`, `4fcf8d4`, `fa24aa7`), tests adaptés (`45c2ab7`) ; recette et CI à confirmer. Montage RAW toujours bloqué, inspection sans montage préservée. Les modules d’analyse, dont bureautique et images, sont retirés de la checklist immédiate à la demande de l’utilisateur ; leur fonctionnement et leur recette seront repris séparément, sans validation anticipée.
- [ ] Ajustement GUI Qt après retour visuel : bandeau montage pleine largeur sur deux lignes, titre et état de montage intégrés, résumé de l’affaire active (entité locale, opérateur actuel, référence, date, preuves, dossier, description) dans Gestion de l’affaire. Titre agrandi à gauche, état investigation uniquement dans le bandeau (et rappel global en pied de fenêtre), commandes et titre Montage/Démontage à droite. Livré `f8df468`, `301622b`, test Qt adapté ; recette et CI à confirmer. Aucun changement de politique RO ni de scripts.
- [ ] Finition GUI Qt : maquette validée le 8 décembre 2026 ; trois cartes Gestion/Importation/Exportation, boutons compacts avec icônes et couleurs sémantiques, zone Montage/Démontage encadrée, radios contrastées, format RAW conditionnel et rappel de la politique RO. Livrée (`e187d2b`, `fec2a70`), test de structure et traduction ajouté (`6a1e802`). Recette graphique et CI à confirmer ; aucun changement de logique métier ni activation du montage RAW.
- [ ] Analyses bureautique/images : migration graphique livrée (`0469764`, `3c5f24a`, `eabb8ef`) ; tests et recette à confirmer, conserver le parcours historique. 


### Recette des correctifs — lot 3 (7 décembre 2026)

Parrot OS, commit `3189d74` : 16 validés, 1 anomalie, 0 non testé sur 17 essais ; remarques complémentaires hors décompte. Historique intégral dans [tests.txt](tests.txt).

- [x] Stabilité Qt : navigation rapide entre preuves mixtes, dernier aperçu correct, ouvertures DOCX répétées, interface réactive et fermeture normale ; aucun nouveau crash signalé.
- [x] Fermeture d'affaire : refus avec support d'investigation monté, fermeture après démontage, acquis du lot 2 préservés.
- [x] Copies locales : fichier, dossier, nom de destination et bilan ; métadonnées/HEX/ASCII.
- [x] Démontage avec référence complète : progression, encadrés, bilan et compteurs, intégrité et sortie 0 validés dans l'essai nominal.
- [x] Intégrité USB : cycle de référence corrigé et validé fonctionnellement au lot 4 sur un support ; conserver tests de non-régression et cas d'erreur. Progression au montage validée au lot 5.
- [x] Présentation compacte du triage USB et chemin du rapport validés aux lots 4–5 ; cas limites de sélection et largeur à recetter.
- [ ] Recensement automatique enchaîné : étapes identifiées et fonctionnement validés ; présentation globale logs au-dessus / avancement permanent en bas à concevoir et recetter après accord.
- [ ] CI et tests automatiques précédemment ajoutés : résultats non confirmés ; contrôle des opérations en cours lors de fermeture à recetter séparément.

### Recette lot 5 — 7 décembre 2026

Parrot OS, commit `b7a251b` : 5 validés, 1 anomalie sur 6 essais. Historique intégral des lots 4 et 5 dans [tests.txt](tests.txt).

- [x] Montage complet : progression SHA-256 sans accumulation, référence créée, sortie 0.
- [x] Montage rapide : affichage fonctionnel jusqu'à la fin du recensement.
- [x] Sélection USB : indices croissants, chemins vert gras, détails lisibles, sans fond bleu.
- [x] Triage USB : titre sécurité sans doublon et rapport correctement encadré.
- [x] Recensement : activités fichiers, MIME, index SQLite et PDF correctement identifiées.
- [ ] Bilan du recensement : fonctionnement validé, présentation finale non validée. Les journaux complet et rapide indiquent 214 fichiers, index complet, 0 diagnostic, 6 extensions trompeuses, PDF créé et copié dans l'affaire, sortie 0.
- [ ] Évolution du moteur commun demandée : étapes simples numérotées ; journaux dans des cadres gris « Logs – étape X » ajoutés au-dessus du panneau dynamique d'avancement global qui reste en bas pendant l'exécution, y compris avec un historique volumineux. Conserver les détails, diagnostics, preuves, états d'erreur et sorties machine ; à la fin remplacer le panneau par un bilan compact. Maquette validée par Kali le 7 décembre 2026 ; premier lot d'implémentation livré, recette ouverte. Appliquer d'abord au parcours triage/montage/recensement puis envisager la généralisation sans invalider les acquis.
- [ ] Tests encore ouverts : sélection multiple effective et annulation Q, terminal étroit, FR/EN, NO_COLOR, stdout machine, contrôles RO et non-régression Qt sur la version courante, cas d'erreur du cycle d'intégrité et CI. Ne pas les déclarer réussis par extrapolation.

### Lot 6 — moteur visuel commun

- [x] Lot 7, moteur commun (`e0b1b82`) : les événements Bash et leurs journaux passent par un flux ordonné. Les lignes sont conservées en scrollback par étape, les cadres de repli sont aplatis et les logs courants ne repeignent plus le panneau à chaque ligne. Tests à 32 colonnes, avec 310 lignes, annulation et sortie 23 en pseudo-terminal.
- [x] Interruption synthétique : Ctrl+C renvoie 130 avec bilan dans le moteur et sans trace Python dans le mode de repli. Essais réels en pseudo-terminal à 80 et 30 colonnes.
- [x] Lot 10 : quand l’inventaire déborde, il reste intégralement dans le scrollback, avec une seule copie. La saisie et l’avancement compact restent visibles. Cas synthétique de 20 partitions à 40 × 20.
- [ ] Recette de ce lot sur Parrot : sélection multiple et annulation Q, Ctrl+C, redimensionnement pendant la sélection, montage complet/rapide et démontage correspondant. Sous 32 colonnes ou 18 lignes au lancement, le terminal utilise le rendu de repli interactif.

- [ ] Retours de recette : montage complet et rapide, recensement et PDF fonctionnels, sortie 0 ; panneau global et logs observés. Annulation Q et défilement volumineux non confirmés. Finitions demandées : prompt jaune compact, gras et indicateur clignotant selon terminal, WAIT, DIFFÉRÉ explicite.
- [ ] Extension livrée : étapes personnalisables (`70b6ca6`), prompt (`c59ca81`, `d4c2094`), démontage depuis affaire (`31d0661`, `3958d95`). Vérifier montage, saisie, annulation et démontage complet/rapide ; tests physiques et CI non confirmés. Regroupement exhaustif des logs et suppression des cadres imbriqués dans les logs encore ouverts.

- [x] Maquette validée : journaux gris par étape, avancement global en bas, bilan final.
- [ ] Régression lot 6 (`416a4a3`) : préparation bloquée par le verrou Core ; le wrapper Python ne transmettait pas le descripteur hérité à son enfant. Correctif `6f2f9f2` transmet uniquement le descripteur /run/lock au processus opérationnel, y compris en fallback ; verrou exclusif préservé. Bilan final sans cadre imbriqué (`e7aa579`). Recette et CI à confirmer.
- [ ] Première intégration GUI triage/montage/recensement : session Rich commune, événements explicites, journaux en scrollback et bilan sur résultats réels. Commits `7f34d6f`, `d8a5f30`, `cb739ed`, `89a1b5d`, `a4e15f8`. Recette physique et tests automatiques à confirmer ; les autres parcours conservent leur rendu actuel.
- [ ] Vérifier sélection/annulation, montage complet/rapide, protections RO, rapport/index, défilement et fenêtre étroite ; vérifier les cas vides, erreurs et fallback sans terminal. Généralisation après validation.

### Développement et recette
- [x] Lot 8 (`035254c`) : l’indice et le chemin monté sont vérifiés séparément de la ponctuation. La recette synthétique antivirus utilise un dossier existant et confirme qu’un rapport partiel conserve le code 2 en mode texte. La fixture de recensement transmet les diagnostics MIME attendus par l’indexeur.
- [x] Recensement manuel d’une affaire raccordé au moteur commun, avec quatre étapes et conservation du journal, du code et des résultats. Déclenchement documenté par test d’adaptateur ; rendu générique testé en pseudo-terminal.
- [ ] Recette sur Parrot du recensement manuel avec un seul montage RO, en FR/EN et en terminal réduit. Comparer le bilan, le PDF et les fichiers de résultat.
- [x] Lot 9 (`b510498`) : démontage de /stockage depuis les actions rapides raccordé au moteur commun. Une lecture impossible de l’inventaire initial ou final donne un état d’erreur et empêche le nettoyage fondé sur un état inconnu. Couverture synthétique pour zone vide et deux échecs de lecture.
- [x] Lot 11 (`3ea953d`) : montage de /stockage depuis les Actions rapides raccordé au moteur commun. Sélection, confirmation RW et bilan instrumentés. Les fixtures couvrent un montage confirmé, un refus de confirmation et une zone déjà occupée.
- [x] Lot 12 (`276f7e1`) : un état RW final illisible ou RO renvoie une erreur dans le parcours géré, même si le montage a été accepté. Tests synthétiques pour ces deux états et pour un refus du moteur de montage.
- [x] Validation de la présentation : le prompt de confirmation RW du stockage est distingué de la confirmation d’acquisition et de clonage.
- [x] Recette physique du montage /stockage sur Parrot : sélection, confirmation/refus RW et bilan validés le 8 décembre 2026 (référence `8c1c173`). Contrôle spécifique de non-modification d’un support RO concurrent non confirmé dans le retour ciblé ; conserver ce contrôle de sécurité ouvert.
- [ ] Recette matérielle du démontage de /stockage avec un volume RW jetable, après l’avoir utilisé, puis contrôle du bilan et du journal.
- [ ] Recette antivirus ciblée sur Parrot (lot 5 : cycle complet/rapide et progression SHA-256 validés, nouvelle présentation globale à concevoir, erreur PPT non retestée) : fichier de test non dangereux, fichier sain, archive chiffrée, Office ancien ou non lisible, gros fichier, moteur silencieux, erreur partielle, interruption et affaire avec support déjà monté. Vérifier le traitement de l’erreur .ppt et du démontage signalés dans Vigil 4 sur la version réellement installée, sans affirmer qu’ils persistent. Garder la détection positive même si un contrôle échoue ; séparer verdict, couverture, exclusions, erreurs et codes de sortie. Comparer terminal, JSON, PDF et journaux.
- [ ] Finaliser le moteur de rendu commun. La recette manuelle Parrot du 7 décembre 2026 (commit testé non renseigné) a validé 10 essais, signalé 4 anomalies et laissé 6 essais non réalisés ; détail dans [tests.txt](tests.txt). Le chantier global reste ouvert.
  - [x] Ouverture de Vigil et terminal d'activation des protections ; ouverture d'une affaire existante ; sortie de Vigil et bilan de fermeture.
  - [x] Montage et démontage d'un stockage externe dans `/stockage`.
  - [x] Copie d'un fichier et d'un dossier dans l'affaire, bilan et nom de destination validés au lot 3.
  - [x] Mise à jour ClamAV en ligne et mise à jour des signatures depuis USB.
  - [x] Lancement d'un recensement sur clé USB (hors validation du bilan final et des rapports).
  - [x] Stabilité de l'explorateur et fermeture d'affaire après démontage, validées au lot 3.
  - [x] Démontage nominal SHA-256 complet et présentation du bilan, validés au lot 3.
  - [ ] Consolider la session visuelle triage/montage/recensement selon la maquette à valider au lot 5 ; conserver le cycle d'intégrité et la sélection compacte déjà validés.
  - [ ] Recetter l'annulation depuis le menu de sélection, l'installation/actualisation YARA, l'affichage des signatures déjà à jour, les analyses bureautique et images, l'affichage final et la génération des rapports.
  - [ ] Terminer les migrations résiduelles et inventorier les autres scripts d'analyse et opérations annexes. Vérifier « Informations complémentaires » en haut, clear après le nom de rapport, positifs dans les cadres, numéro [1] en évidence et retours à la ligne, NO_COLOR, terminaux étroits et sorties non interactives. RAW/clonage : non-régression de la ligne dédiée, débit/phase/volume et bilan compact durée + intégrité. Compteurs et ETA seulement si mesurables.
- [ ] Améliorer les PDF déjà fonctionnels et recetter FR/EN : couverture avec logo entité en grand, logo Vigil en en-tête récurrent, nom de rapport propre, entité, opérateur, date/affaire, commentaire, signature, verdict et réserves. Sommaire, identification support avec série et RO, moteurs/signatures au début, avertissement base vieillissante et « scan incomplet » quand pertinent. Corrélation par chemin et provenance, regroupements par fichier, arborescence des extensions trompeuses, couleurs + symboles compatibles daltonisme. Mesurer la densité sur supports représentatifs, en A4 et en niveaux de gris ; conserver chemins, règles, limites, empreintes et données exhaustives dans le rapport ou une annexe référencée.
- [ ] Consolider la maintenance ClamAV/YARA : mises à jour en ligne et paquet signé hors ligne, état et âge des signatures, catalogue CLI/GUI (installation par sélection ou tout, suppression, état et logs), validation avant activation, caches vérifiés, provenance/version/empreinte, dédoublonnage, exclusion des règles obsolètes et qualification PDF/Android/virtualisation. Règles Analyst non dégradées ; correspondance générique ≠ malware. Continuer à réduire les faux positifs sur documents légitimes ; envisager clamd seulement en option après vérification. Pas de nouveau profil de scan.

### Inventaire de migration du rendu

| Parcours | Rendu actuel |
| --- | --- |
| Triage USB, montage d’affaire, recensement automatique et démontage d’affaire | Session commune à étapes, avec adaptateur shell |
| Recensement manuel lancé depuis une analyse d’affaire | Session commune à quatre étapes, repli existant en sortie redirigée ou intégrée |
| Stockage externe, montage/démontage d’images | Montage et démontage du stockage via les Actions rapides migrés ; parcours images à qualifier |
| Ouverture/fermeture de Vigil | Activation USB et bilan de fermeture raccordés au moteur commun ; recettes nominales validées 18/18 ; CI et cas exceptionnels à confirmer |
| Ouverture/fermeture des affaires, copies locales | Superviseur, dialogues ou progression de transfert ; raccordement aux étapes restant |
| Maintenance ClamAV en ligne et USB | Moteur commun ; recette Parrot `ab1e342` validée 11/11 ; CI et entrée historique autonome refresh à confirmer |
| Maintenance YARA | Console Qt harmonisée, affichage 5/5 validé sur `1ee0de1` ; quatre opérations fonctionnelles et CI à confirmer |
| Scan ClamAV, contrôles complémentaires, recherche de menaces | Rendu partagé partiel, progression ClamAV dédiée, orchestrateur historique pour la chasse |
| Acquisition RAW, clonage, imageur historique | Triage et confirmations partagés, progression de transfert dédiée |
| Office, images, visages, audio, vidéo | Office et images en affaire raccordés au moteur commun, recette ouverte ; autres parcours historiques |
| Archives, gros fichiers, chiffrement, entropie, multi-scan, exports | Présentation historique ou agrégation propre au script |
| Installation, mise à niveau, désinstallation, activation USB, wrappers de compatibilité et diagnostics | Helpers de maintenance ou restitution des scripts délégués ; qualifier la pertinence d’une migration |

### Tests de non-régression P0
- [ ] Syntaxe bash/Python des fichiers modifiés, CI complète, GUI sans erreur, orchestration multi-scans et custody, PDF et copies locales ; vérifier le scan autonome et celui en affaire sans démontage intempestif.
- [ ] Recensement et recherche de menaces : fichiers trompeurs, vides, sans extension ou inconnus, documents légitimes, entropie élevée, binwalk absent, index SQLite/TSV et requêtes, rapport unique, export accepté/refusé/annulé/en erreur, mode autonome et en affaire, nettoyage et journalisation. Arbitrer conservation des runs vs purge historique avant changement de politique ; ne jamais supprimer les preuves d'autres runs ou affaires.

## P1. Protection du poste et parité des parcours existants
- [ ] Établir la matrice GUI/CLI/shell/scripts : même service Core, contextes et résultats structurés, traduction, contrat JSON, preuve par parcours. Vérifier et si nécessaire aligner `vigil` sans argument sur l'aide CLI (pas de shell ou TUI automatique), conserver `vigil shell`, `vigil gui`, `--help`, `--version`, alias existants, y compris TUI gelée, aide compacte, arborescence et autocomplétion. Tester avec et sans TTY et préserver stdout JSON.
- [ ] Triage et montages : identité revérifiée, /investigation strictement RO, /stockage séparé RW, lecture bloc directe pour RAW, interdiction de démonter pendant une opération, journal d’audit. Harmoniser USB et images, contrôler les formats réellement supportés (RAW/DD/IMG/ISO/E01, GPT/AFF/MTP à qualifier selon capacité). Rejouer « invalid storage context » seulement si reproductible ; tester conflit, débranchement, annulation et restauration après arrêt brutal. Contrôler SHA-256 et distinguer validation rapide d’une empreinte intégrale. Recette sur VM puis supports jetables ; le RO logiciel ne remplace pas un bloqueur matériel.
- [ ] Privilèges précis, pas de sudo général sans mot de passe, opérations sensibles bornées, analyseurs isolés, confirmations et restauration système vérifiée. Installation native : XDG, dépendances, profils d’installation, purge/réinstallation, mise à jour et diagnostic. Priorité Parrot/Debian puis Ubuntu/Kali/Fedora/Arch-Omarchy/openSUSE selon la matrice ; noter seulement ce qui a été réellement testé. Terminal, SSH/headless, X11/Wayland/Hyprland. Ne pas déclarer un bug ancien encore présent sans reproduction.
- [ ] Ancien chantier de parité Textual suspendu ; aucune évolution ni suppression avant arbitrage de fin de projet.
- [ ] Affaires et preuves : export « Créer l’archive complète » réellement réimportable sur un second poste, variantes immuables, intégrité, provenance et journal, noms de copies liés au support et non « contenu ». Recetter archives et migrations sans perdre les formats anciens ni les preuves. Scanner un support d’affaire déjà monté sans le remonter/démonter.

### Tests de non-régression P1
- [ ] Recette VM Parrot/Debian fraîche depuis un compte ordinaire : installation, profils, lanceurs/raccourci, inventaire APT, entité/opérateur, signatures, clé de mise à jour officielle, purge et réinstallation ; puis distributions et environnements graphiques cibles.
- [ ] USB physique en VM/poste jetable : baseline, HID composite, whitelist/blacklist et restauration udev, périphérique déjà présent ou tardif, sélection et rafraîchissement, identités/indices, annulation, absence de support, rapport et custody, protections bloc/RO/RW, conflits et interruption ; vérifier la préservation des périphériques de travail. Ne pas traiter MTP comme RO garanti.
- [ ] Parcours GUI/CLI : sélecteurs, filtres, presets, multi-scans, paramètres, défilement, terminaux et Chafa FR/EN, affichage des copies, dialogues, export/import et SHA-256 ; fixture et second poste, crash et restauration. Références : `docs/fr/development/native-recette.md`.

## P2. Supervision, workflows personnalisés et recherche
- [ ] Dashboard d’enquête avec état affaire, opérateur, protections, supports, étapes faites/restantes. Historique des exécutions, file durable, suivi CPU/RAM/E/S/espace, erreurs, annulation et nouvelle tentative ; reprise/checkpoint seulement où le contrat le garantit. Pas de daemon permanent côté Analyst par défaut.
- [ ] Éditeur de workflows : intégré au chantier prioritaire R5 ci-dessus, à ne pas développer séparément.
- [ ] Recherche globale/indexation, filtres/tableaux avancés, tags/annotations/favoris/collections, comparaison de preuves, inventaires et acquisitions. Prolonger la corrélation AV déjà disponible vers une fiche de preuve explicable (type apparent/réel, chemins, provenance, moteurs, limites), sans double comptage ni score opaque.

## P3. Modules DFIR supplémentaires
- [ ] Après validation de la refonte globale des modules (R1–R7), extensions complémentaires par lots, sans dupliquer les moteurs R7 : registre Windows et USB, EVTX, Prefetch/Amcache/Shimcache, LNK/Jump Lists, MFT/USN, miniatures, PE et BOOTSTAT ; puis navigateurs/SQLite, EXIF et journaux Linux selon périmètre validé. Préserver contexte, provenance, tests synthétiques et lecture seule. Pas de collecte de secrets hors périmètre probatoire autorisé.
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

- [ ] Recensement : décision remplacée par R1–R4 (index du montage réutilisé, analyse indépendante retirée après validation) ; seuils d’entropie et qualification des extensions inconnues à préciser dans ces lots.
- [ ] Évaluer les modules complémentaires historiques : clés produit/BOOTSTAT, empreintes multi-algorithmes, SQLite/ESEDB, encodages, indexation avancée, Xbox/XTAF, MTP/Android, captures visuelles de custody. Toute collecte sensible reste strictement limitée au périmètre probatoire autorisé. Évaluer les dépendances avant engagement.
- [ ] Vérifier les contrats historiques F01–F27 et la matrice de parité avant retrait de composants ; ne pas réintroduire les anciens parcours contradictoires.

## Références et suivi

- Source active unique : ce fichier. Les détails historiques sont consultables dans le [snapshot de la consolidation](https://github.com/Gvte-Kali/vigil/blob/823ab295256473eecbf5f5fb0c8ea4e99699b23b/ROADMAP.md), [todo.txt](https://github.com/Gvte-Kali/vigil/blob/823ab295256473eecbf5f5fb0c8ea4e99699b23b/todo.txt), [todo_tests.txt](https://github.com/Gvte-Kali/vigil/blob/823ab295256473eecbf5f5fb0c8ea4e99699b23b/todo_tests.txt), [tests.txt](https://github.com/Gvte-Kali/vigil/blob/823ab295256473eecbf5f5fb0c8ea4e99699b23b/tests.txt) et [post-install-checked.txt](https://github.com/Gvte-Kali/vigil/blob/823ab295256473eecbf5f5fb0c8ea4e99699b23b/post-install-checked.txt). Les anciens statuts ne sont pas automatiquement des exigences actives ; les détails encore pertinents sont à rapprocher des lots lors de leur recette.
- [Commit de référence](https://github.com/Gvte-Kali/vigil/commit/8e04bd744ce0c2cd23665a754ef4547523706fee) et [job CI USB](https://github.com/Gvte-Kali/vigil/actions/runs/47131910317/job/144343604877) ; [documentation](https://gvte-kali.github.io/vigil/).
- [x] Inspection RAW sans montage : rejeter les partitions MBR qui se chevauchent tout en conservant les indices de la table. Vérifié sur des images synthétiques, avec contrôle du contenu, du lien symbolique final et du remplacement du fichier pendant le calcul SHA-256.
- [ ] Montage RO d’images : le garde actuel du Device Manager refuse les périphériques loop et vérifie l’identité d’un disque physique, sans attester le fichier derrière un loop. Le Core ne dispose pas d’un parcours privilégié existant qui relie le descripteur ouvert en lecture seule au périphérique bloc correspondant. Avant intégration, définir ce parcours, vérifier l’identité du fichier et le RO du bloc et du montage, exclure la relecture du journal susceptible d’écrire, et tester le nettoyage du montage et du loop après échec. Aucun montage d’image validé.
- [ ] Recette physique du stockage sous Parrot.
- [x] Inspection RAW rattachée à une affaire : entrée d’audit créée après une inspection réussie avec `vigil evidence inspect-raw IMAGE --case-id ID --operator NOM`. Chemin, taille, SHA-256 et partitions conservés. Le mode autonome conserve sa sortie JSON. Vérifié sur des fichiers synthétiques.
- [x] Sélecteur Textual à 76 × 23 : reproduit le décalage entre la liste et le premier clic sur données synthétiques. Le focus initial défile sans animation depuis `dcfee1c`. Après correction, 24 parcours souris/clavier consécutifs réussis. La recette interactive Parrot reste ouverte.
- [x] Annulation du montage de stockage (`d40bc04`) : sur fixtures, Q, actualisation suivie de Q et fin de saisie à la sélection ou à la confirmation arrêtent l’opération sans passage en RW ni montage. La recette sur support physique reste ouverte.
- Validation automatisée sur `d40bc04` : 372 tests réussis sous Debian 13, dont le premier clic du sélecteur. Détail dans [tests.txt](tests.txt).
