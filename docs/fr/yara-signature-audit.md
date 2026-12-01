---
layout: reference
title: "Audit des signatures YARA"
permalink: /fr/yara-signature-audit/
translation_key: yara-signature-audit
nav_exclude: true
redirect_from:
  - /yara-signature-audit.html
  - /yara-signature-audit/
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
| JPCERTCC/jpcert-yara | `7837438e7bcb100bcc7f9d2be09152b19d967c0c` | BSD-3-Clause | 86 | 32 nouvelles règles ajoutées. MedusaLocker3 était déjà intégré. |
| mandiant/red_team_tool_countermeasures | `3561b71724dbfa3e2bb78106aaa2d7f8b892c43b` | BSD-2-Clause | 173 | Aucune règle active. GORAT macOS retiré à la suite de son classement contextuel. |
| elastic/protections-artifacts | `418cfd9aaa89ffc4b6a55e3d01c384facf4fd548` | Elastic License 2.0 | 1 057 | 31 candidates compilées localement. Entrées hors catalogue officiel. |
| Neo23x0/signature-base | `a09dc48ba4078e10d725169e860ef6a7fa598d79` | DRL 1.1 | 756 | Attribution des auteurs dans les alertes et rapports requise avant intégration. |
| Yara-Rules/rules | `0f93570194a80d2f2032869055808b0ddcdfb360` | GNU GPL v2 à la racine | 566 | Quatre fichiers candidats sous GPLv2. Aucune importation depuis ce dépôt. |
| Volexity/threat-intel | `683296427d8c7f08938ce6c587f618c938cf4c54` | BSD-2-Clause | 27 | 8 règles retenues dans la sélection ciblée. Le fichier DISGOMOJI reste hors sélection. |
| bartblaze/Yara-rules | `5cc871d82361de8a80d387ec8bbd01fe4258b4a9` | MIT | 110 | 19 règles intégrées. Fichier LNKR écarté pour les branches à faible seuil sur des chaînes JavaScript banales. |
| advanced-threat-research/Yara-Rules | `1919562a59f190bda60c982424f6a24c542ee3e0` | Apache-2.0 | 125 | 23 règles retenues. Le candidat VBS Mykins reste hors du catalogue pour ses alternatives courtes et son faible seuil. |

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

## Bart Blaze

La révision Git `5cc871d82361de8a80d387ec8bbd01fe4258b4a9` a été confirmée
sur le dépôt amont. L’inventaire fourni compte 111 fichiers et 144 règles,
dont 23 candidates. Les empreintes des fichiers candidats ont été comparées
aux blobs amont. La licence MIT est incluse.

Le catalogue intègre **8 règles standard et 11 supplémentaires en
approfondi**. Le fichier GootLoader sans extension amont est distribué
avec l’extension `.yar`. Le fichier IcedID contient seulement la règle
sélectionnée. Huit règles Windows déclenchaient sur les motifs cités
dans le rapport d’audit. Une garde PE leur a été ajoutée tout en conservant
leurs conditions amont. Le manifeste conserve les deux empreintes et le
détail des adaptations. Cette garde limite la détection aux fichiers PE.

Jupyter et Pulsar restent en réserve pour leurs correspondances textuelles.
RoyalRoad RTF demande un corpus documentaire élargi. La règle structurelle
WinRAR ADS reste hors du catalogue antivirus. Le rapport d’audit a été
rescanné après ces décisions. Les deux profils y produisent zéro
correspondance. Le test CryLock vérifie les mêmes marqueurs dans du texte
et dans une fixture PE synthétique inerte.

## Elastic Protections

L’audit fourni recense 3 070 règles dans 1 057 fichiers. Il propose
44 candidates pour le profil approfondi. Aucun candidat standard.
La révision Git `418cfd9aaa89ffc4b6a55e3d01c384facf4fd548` a été confirmée
sur le [dépôt Elastic Protections](https://github.com/elastic/protections-artifacts).
Les SHA-256 des 31 fichiers qui contiennent les candidates correspondent
aux empreintes de l’audit.

Les 13 signatures d’outils offensifs ou à double usage ont été écartées.
Les 31 autres déclarations ont compilé individuellement et ensemble
avec yara-python 4.5.4, sans inclusion ni avertissement. Elles ont produit
zéro correspondance sur les 15 fichiers sains de recette et sur le rapport
d’audit. Ce contrôle local ne valide ni le taux de détection ni le taux de
faux positifs sur un corpus représentatif.

L’[Elastic License 2.0](https://www.elastic.co/licensing/elastic-license)
autorise la redistribution selon ses propres conditions, qui comprennent
une restriction de certains services hébergés ou gérés. Les droits
d’intégration au catalogue officiel distribué avec Vigil sous GPLv3
restent à établir selon le critère de licence du projet. Aucune signature
Elastic n’est incluse dans le paquet. Les opérateurs autorisés peuvent
suivre le [parcours d’import local](actions/antivirus.md#import-local-de-règles-tierces).

## JPCERT/CC et Mandiant

L’audit JPCERT/CC propose 36 règles sur 239 déclarations. Les révisions
Git et les empreintes des fichiers candidats ont été vérifiées. La licence
BSD-3-Clause d’origine accompagne les signatures. Les fichiers mixtes
ont été réduits aux déclarations retenues, avec leurs imports et leurs
mentions. Le manifeste enregistre les empreintes amont et locales.

Sont ajoutées **19 règles standard** et **13 règles supplémentaires en
approfondi**. Quatre candidates au profil approfondi déclenchaient sur
des motifs cités dans le rapport d’audit et restent en réserve :
`BlackTech_AresPYDoor_str`, `Kimsuky_downloader_vbs`, `malware_SysrvBot`
et `backdoor_SysrvBot_webshell`.

L’audit Mandiant classe 24 des 172 règles uniques comme contextuelles.
Aucune n’est activée dans les profils antivirus. La règle macOS GORAT,
auparavant en approfondi, est retirée selon ce classement. Les deux
profils ne trouvent aucune correspondance YARA sur les deux rapports
d’audit après ces changements.

## Volexity

À la révision `683296427d8c7f08938ce6c587f618c938cf4c54`, les huit règles
retenues renvoient à la licence BSD-2-Clause du fournisseur, incluse dans
le paquet. Quatre signatures de la campagne UTA0560 entrent en Standard.
Les deux signatures Govershell et les deux Brickstorm entrent en
Approfondi. Les trois extraits conservent leurs imports, métadonnées et
empreintes amont. Les règles d’exploitation, les règles de reconnaissance,
les macros, les webshells et les extensions DeepData restent hors de cette
sélection. Les deux profils ont produit zéro correspondance sur les
rapports d’audit Volexity et Signature Base.

## Signature Base

La révision Git `a09dc48ba4078e10d725169e860ef6a7fa598d79` correspond à
l’audit. Les 44 candidates Standard et les 50 candidates Approfondi
renvoient à 51 fichiers présents à cette révision. La DRL 1.1 demande
de conserver l’attribution des auteurs dans chaque message de détection,
en plus des mentions accompagnant la redistribution. Vigil affiche
actuellement l’identifiant et la collection dans ces messages. Le
catalogue officiel ne contient aucune règle Signature Base. La validation
des licences individuelles et la propagation de l’attribution aux
alertes et rapports restent nécessaires avant intégration.

## YARA Community et ESET

L’identifiant `0f93570194a80d2f2032869055808b0ddcdfb360` correspond au
commit du dépôt Yara-Rules/rules. Son arbre est
`641f8f6e9d2723dc960b7bc751da371d13c66ad8`. Les en-têtes des quatre
fichiers contenant les dix candidats Stuxnet, AsyncRAT, Petya et WannaCry
reprennent la mention GPLv2 du dépôt. Une autorisation compatible avec la
redistribution dans le catalogue GPLv3 de Vigil n’a pas été établie.
Aucun de ces fichiers n’est intégré.

Linux/Moose et Linux/Onimiki avaient été repérés dans l’examen précédent
de YARA Community. Le profil Approfondi intègre maintenant leurs fichiers
originaux, pris directement dans le dépôt ESET à la révision
`8921a81d245cce3f9b7a199b123d221ed8f1fe33`. Ils sont conservés à
l’identique, avec leurs mentions BSD-2-Clause, leur licence et les
empreintes dans le manifeste. Ils ajoutent trois signatures et une
règle auxiliaire privée. Les deux profils produisent zéro correspondance
sur le rapport d’audit YARA Community.

## Recette mesurée

Python 3.12 et yara-python 4.5.4. Compilation stricte, sans inclusions.
Corpus sain de 15 fichiers : texte de formation, scripts d’administration,
configuration, Autorun sans commande, OOXML, PDF, ZIP, PNG, WAV et deux
binaires ELF système et deux lanceurs Windows fournis avec pip. Les deux profils ont scanné ce même petit corpus
directement avec le moteur YARA, sans les autres heuristiques de Vigil.

| Profil | Règles compilées, EICAR compris | Temps compilation | Cache | Scan des 15 fichiers |
|---|---:|---:|---:|---:|
| Standard | 330 | 245,68 ms | 3 134 793 octets | 13,12 ms |
| Approfondi | 380 | 222,10 ms | 3 353 948 octets | 12,96 ms |

Aucune correspondance, aucun avertissement et aucun délai d’expiration sur ce
corpus. Le pic RSS du processus de mesure est de 64 872 Kio après les deux
profils. Les durées sont celles d’un seul passage. Les tests positifs
utilisent EICAR et un marqueur de règle personnalisée inoffensif. Ils
vérifient le chemin de détection et non le taux de détection sur malware réel.

Aucun échantillon malveillant n’a été collecté ou exécuté. La couverture
reste concentrée sur les exécutables, particulièrement les rançongiciels.
Les documents malveillants, scripts de propagation USB, LNK, Android et
charges d’exploitation demandent encore des signatures spécifiques et une
recette élargie. Les règles statiques ne couvrent que les octets accessibles
au moteur. Aucun taux de faux positifs en production ne découle de cet échantillon.
