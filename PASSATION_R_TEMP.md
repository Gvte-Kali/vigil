# Checklist temporaire de passation R1–R7

Instantané du 9 décembre 2026 après le lot `cc7d8ba`, sur la branche `rework-core-modules`. Consulter `AGENTS.md`, `ROADMAP.md` et `tests.txt` avant de reprendre. La feuille de route et le journal des tests restent les références. Supprimer cette checklist une fois la passation reprise.

## Point de reprise

- [ ] Organiser la recette R2/R3 sur une affaire de test avec un support réel monté via Vigil, sous Linux 6.8 ou plus récent. Régénérer l’inventaire après mise à jour. Le sandbox Cloud refuse actuellement le montage isolé avec `unshare` parce que `/proc/self/uid_map` est en lecture seule.
- [ ] Depuis Qt, exécuter **Entropie de l’inventaire**, filtrer les résultats, qualifier une exécution et générer un PDF. Via la CLI, comparer `vigil cases snapshots CASE_ID` et `vigil analysis entropy CASE_ID SOURCE_ID SNAPSHOT_ID --operator NOM`.
- [ ] Sur une fixture physique dédiée, vérifier que démontage, remplacement, clone et remontage invalident la liaison précédente. Vérifier la réutilisation de la copie probatoire via `vigil analysis entropy-evidence CASE_ID EVIDENCE_ID --operator NOM` et le maintien de la lecture seule du support.
- [ ] Noter le commit exact, le noyau, le type de support, les sorties et les écarts dans `tests.txt`. Mettre à jour les cases correspondantes dans `ROADMAP.md` après validation.

## État par étape

- [x] **R1.** Audit des manifestes, chemins historiques, index, migrations, droits, sorties et intégrations. Contrats et critères de recette dans R1.3.
- [x] **R2 sur fixtures.** Schéma SQLite v8, contexte de montage local, octets exacts des chemins, inventaires et résultats. Archives v5 et remappage des références de preuves à l’import. Lecteurs v2–v4 conservés.
- [ ] **R2 sur matériel.** Confirmer les identités et la couverture sur des affaires et matériels réels. Les inventaires v7 et importés se consultent hors montage. Une lecture de source exige un nouveau recensement avec une liaison locale vérifiable.
- [x] **R3 pilote.** Entropie Shannon sur inventaire ou copies probatoires, SHA-256 intégral des copies même en mesure préfixe, annulation et récupération, workflow ordonné d’un moteur, qualification et PDF.
- [ ] **R3 intégration.** Après recette du pilote, adapter l’antivirus existant au Core. Conserver les deux profils, les cinq verdicts, la provenance, les montages et les PDF historiques jusqu’à la parité vérifiée.
- [x] **R4 partiel.** Filtres de taille inclusifs dans l’explorateur Qt et via `vigil cases index-files --min-size/--max-size`.
- [ ] **R4 moteurs.** Adapter archives, crypto, formats, documents et multimédia au Core avec des fixtures distinctes. Mesurer la parité et faire la recette avant tout retrait de parcours historique. Vérifier ensuite quels points d’entrée de recensement sont effectivement redondants.
- [x] **R5 pilote.** Éditeur JSON Qt et CLI, plans Shannon ordonnés, révisions historisées, import/export portable, archives d’affaire, résultats et PDF.
- [ ] **R5 multi-moteurs.** Étendre la validation des paramètres, dépendances, périmètres et vues Qt dès la livraison des moteurs R4. Recetter la composition et l’accessibilité sur le poste réel.
- [x] **R6 pilote.** PDF de workflow, fiche de preuve et rapport d’affaire depuis l’état persisté ; génération après réimport vérifiée. `vigil reports case-pdf CASE_ID DOSSIER` et option `--evidence-id EVIDENCE_ID`. L’association des constats à une preuve compare digest et taille. Les PDF sont écrits dans le dossier choisi.
- [ ] **R6 couverture.** Intégrer les sorties structurées des autres moteurs au rapport consolidé et contrôler les rapports d’affaires réelles, les limites et diagnostics par moteur et l’exhaustivité de l’export/réimport. Les rapports historiques restent accessibles par le catalogue existant.
- [x] **R7 premier lot.** Chronologie du journal persisté via Qt et `vigil cases timeline CASE_ID`. Correspondance SHA-256 exacte sur les métadonnées des preuves enregistrées via `vigil cases match-sha256 CASE_ID SHA256...`.
- [ ] **R7 clôture.** Définir les périmètres des traces système, de la récupération et des autres IOC, puis valider séparément leurs protections, leurs états partiels et leur couverture. Recette transverse Parrot, comparaison Qt/CLI, documentation FR/EN et validation utilisateur avant de reprendre les chantiers différés.

## Vérification rapide

Avec l’environnement Python du projet, ReportLab et pypdf :

```sh
python -m unittest discover -s tests -p test_workflows.py -v
python -m unittest discover -s tests -p 'test_cli*.py'
python -m unittest discover -s tests -p test_case_import.py
python -m unittest discover -s tests -p test_case_export.py
git diff --check
```

Résultats locaux sur le lot `cc7d8ba` : 12 tests workflows, 17 CLI, 10 import et 6 export réussis. CI verte sur `cc7d8ba` pour antivirus (48285407059), CLI (48285407100) et shell (48285407129). Les quatre anomalies de suite globale relevées précédemment sur `37afbcf` sont documentées dans `tests.txt` ; aucune nouvelle suite globale n’a été exécutée dans ce lot.
