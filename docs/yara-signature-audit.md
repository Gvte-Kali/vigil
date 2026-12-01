---
layout: default
title: Audit des signatures YARA
nav_exclude: true
---

# Audit des signatures YARA pour supports USB

Date de recette locale : 1 décembre 2026. La base active est le manifeste
`config/yara/manifest.json`. Les fichiers tiers sont redistribués avec leurs mentions d’origine. Les
extraits de fichiers mixtes sont signalés dans le manifeste et dans leur en-tête.
Les licences originales sont conservées dans `config/yara/licenses/`.

## ReversingLabs

Inventaire fourni par l’opérateur, puis vérifié sur la révision Git
`e0a0be54aa1e11ccfd6854e4f19e9476f328fd84` de
[reversinglabs-yara-rules](https://github.com/reversinglabs/reversinglabs-yara-rules).
Licence MIT. L’inventaire comptait 310 fichiers et 1 240 déclarations. Les 292
fichiers intégrés correspondent aux décisions STANDARD et DEEP de cet
inventaire. Chaque fichier importé, ainsi que l’identifiant compilé, a été
comparé à l’inventaire et son SHA-256 a été vérifié sur le blob amont.
Les motifs et conditions sont ceux de la révision indiquée.

| Catégorie | Standard | Approfondi supplémentaire |
|---|---:|---:|
| Portes dérobées | 29 | 0 |
| Téléchargeurs | 1 | 0 |
| Infostealers | 8 | 0 |
| Rançongiciels | 234 | 8 |
| Rootkits | 1 | 0 |
| Chevaux de Troie | 5 | 3 |
| Virus | 1 | 2 |
| **Total** | **279** | **13** |

Le solde exact est de **948 déclarations
hors base** : 12 en revue, 4 demandant une correction, 1 PUA et 931 règles de
certificats. Les 18 fichiers laissés à l’écart comprennent donc le fichier
regroupant les règles de certificats. Les motifs relevés incluent des branches
trop permissives, des conditions dont la garde de format ne s’applique pas à
toutes les branches et des limites inhérentes aux détections par certificat.

## Autres sources examinées

Le nombre de fichiers amont est l’inventaire des extensions `.yar` et
`.yara` à la révision indiquée. Hors ReversingLabs, l’examen porte sur les
licences, l’inventaire et des candidats ciblés. Il ne constitue pas un audit
individuel de chacun de leurs fichiers.

| Dépôt | Révision | Licence amont | Fichiers amont | Décision |
|---|---|---|---:|---|
| JPCERTCC/jpcert-yara | `7837438e7bcb100bcc7f9d2be09152b19d967c0c` | BSD-3-Clause | 86 | MedusaLocker3 en standard. AgentTesla orienté mémoire et MalDocinPDF, orienté recherche d’objets embarqués, écartés. |
| mandiant/red_team_tool_countermeasures | `3561b71724dbfa3e2bb78106aaa2d7f8b892c43b` | BSD-2-Clause | 173 | GORAT macOS en approfondi. Le candidat LNKSmasher cible un outil à double usage. |
| elastic/protections-artifacts | `418cfd9aaa89ffc4b6a55e3d01c384facf4fd548` | Elastic License 2.0 | 1 057 | Redistribution avec ce projet non validée. |
| Neo23x0/signature-base | `a09dc48ba4078e10d725169e860ef6a7fa598d79` | DRL 1.1 | 756 | Redistribution avec ce projet non validée. |
| Yara-Rules/rules | `0f93570194a80d2f2032869055808b0ddcdfb360` | GNU GPL v2 à la racine | 566 | Compatibilité des droits par fichier non établie. Le candidat PDF relève d’heuristiques génériques. |
| Volexity/threat-intel | `683296427d8c7f08938ce6c587f618c938cf4c54` | BSD-2-Clause | 27 | Le fichier DISGOMOJI contient des règles pouvant reconnaître un simple chemin de compilation cité dans un document. |
| bartblaze/Yara-rules | `5cc871d82361de8a80d387ec8bbd01fe4258b4a9` | MIT | 110 | Fichier LNKR écarté pour les branches à faible seuil sur des chaînes JavaScript banales. |
| advanced-threat-research/Yara-Rules | `1919562a59f190bda60c982424f6a24c542ee3e0` | Apache-2.0 | 125 | 23 règles retenues. Le candidat VBS Mykins reste hors du catalogue pour ses alternatives courtes et son faible seuil. |

Deux des candidats supplémentaires sont retenus, un par fournisseur BSD.
La règle native EICAR est incluse séparément pour les recettes.

## Advanced Threat Research

L’audit fourni recense 167 règles, dont 24 proposées pour les deux profils.
Les fichiers amont de ces candidats ont été vérifiés par SHA-256 à la
révision indiquée dans le tableau. La licence Apache-2.0 est incluse dans
le paquet.

Le catalogue intègre **18 règles standard et 5 règles supplémentaires en
approfondi**. Pour Derusbi, SoftCell, Darkside et Netwalker, les fichiers
locaux contiennent seulement les déclarations sélectionnées avec les
en-têtes et imports nécessaires. Ces quatre extraits conservent aussi
l’empreinte du fichier amont dans le manifeste.

`Lockbit2_Jul21` reste en réserve. Sa branche `all of them` peut déclencher
une correspondance sans garde de format ni limite de taille. Le catalogue
contient déjà une règle LockBit de ReversingLabs. Les autres règles hors
sélection restent écartées.

## Recette mesurée

Python 3.12 et yara-python 4.5.4. Compilation stricte, sans inclusions.
Corpus sain de 15 fichiers : texte de formation, scripts d’administration,
configuration, Autorun sans commande, OOXML, PDF, ZIP, PNG, WAV et deux
binaires ELF système et deux lanceurs Windows fournis avec pip. Les deux profils ont scanné ce même petit corpus
directement avec le moteur YARA, sans les autres heuristiques de Vigil.

| Profil | Règles compilées, EICAR compris | Temps compilation | Cache | Scan des 15 fichiers |
|---|---:|---:|---:|---:|
| Standard | 299 | 238,79 ms | 3 004 147 octets | 13,90 ms |
| Approfondi | 318 | 255,98 ms | 3 148 924 octets | 17,72 ms |

Aucune correspondance, aucun avertissement et aucun délai d’expiration sur ce
corpus. Le pic RSS du processus de mesure est de 63 680 Kio après les deux
profils. Les durées sont celles d’un seul passage. Les tests positifs
utilisent EICAR et un marqueur de règle personnalisée inoffensif. Ils
vérifient le chemin de détection et non le taux de détection sur malware réel.

Aucun échantillon malveillant n’a été collecté ou exécuté. La couverture
reste concentrée sur les exécutables, particulièrement les rançongiciels.
Les documents malveillants, scripts de propagation USB, LNK, Android et
charges d’exploitation demandent encore des signatures spécifiques et une
recette élargie. Les règles statiques ne couvrent que les octets accessibles
au moteur. Aucun taux de faux positifs en production ne découle de cet échantillon.
