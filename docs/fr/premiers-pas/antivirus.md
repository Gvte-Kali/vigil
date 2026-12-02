---
layout: reference
title: "Première analyse antivirus"
permalink: /fr/premiers-pas/antivirus/
translation_key: premiers-pas-antivirus
nav_order: 2
parent: "Premiers pas"
---
# Première analyse antivirus

Un scan antivirus autonome **ne nécessite pas de créer une affaire**.

1. Préparer une clé USB jetable et des fichiers sans valeur ; vérifier `vigil doctor` et les signatures.
2. Lancer `vigil gui` ou `vigil tui`, puis **Actions rapides → Antivirus**.
3. Identifier la source par port, capacité et partitions ; vérifier le montage sous `/investigation` **en lecture seule**.
4. Choisir **Standard** (ClamAV, YARA ciblé, scripts, Office/macros, PDF, LNK) ou **Approfondi** (YARA élargi, entropie ciblée, réputation SHA-256 locale et signature optionnelle).
5. Lire le verdict **et la couverture**. Les outils optionnels absents, limites ou fichiers non inspectables doivent être signalés.
6. Sauvegarder le rapport PDF, démonter via Vigil et vérifier la restitution avant de débrancher le support.

## Les cinq verdicts

| Verdict | Lecture |
|---|---|
| Aucune menace détectée | Aucune menace identifiée sur ce qui a été examiné |
| Éléments suspects | Indicateurs nécessitant une vérification |
| Menaces détectées | Détection moteur ou signature |
| Analyse incomplète | Tout le périmètre n'a pas été analysé |
| Périphérique bloqué | Protection ou contrôle empêchant l'examen |

**Important :** un scan ClamAV terminé peut conserver une couverture incomplète. `vigil antivirus scan /chemin` est une commande de scan **direct**, distincte du parcours USB consolidé.

Voir [ClamAV et YARA]({{ '/fr/fonctions/antivirus/' | relative_url }}).
