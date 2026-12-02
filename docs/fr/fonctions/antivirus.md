---
layout: reference
title: "Antivirus : ClamAV et YARA"
permalink: /fr/fonctions/antivirus/
translation_key: fonctions-antivirus
nav_order: 2
parent: "Fonctions"
---
# Antivirus : ClamAV et YARA

## À quoi ça sert ?

Détecter des signatures et des indicateurs statiques sans exécuter les fichiers du support.

| Contrôle | Standard | Approfondi |
|---|:---:|:---:|
| ClamAV, YARA ciblé et triage HID | Oui | Oui |
| Scripts, Office/macros, PDF et raccourcis LNK | Oui | Oui |
| Archives et formats suspects | Oui | Oui |
| YARA élargi, entropie et réputation SHA-256 locale | Non | Oui |
| Signature Authenticode optionnelle | Non | Oui |

## Comment l'utiliser ?

Dans **Actions rapides → Antivirus**, choisir la source puis le profil. Pour un diagnostic technique :

```bash
vigil antivirus status
vigil antivirus yara list
vigil antivirus scan /chemin/autorise
```

La commande `scan` traite directement un chemin ; elle est distincte du parcours USB consolidé. Le catalogue YARA accepte des règles locales sous licence : `vigil antivirus yara import regle.yar --profile deep`.

## Résultat et précautions

Lire le verdict et la couverture séparément. `yara-python`, `oletools`, `LnkParse3`, PDFiD et `osslsigncode` sont facultatifs selon les contrôles ; leur absence limite la couverture. Les archives chiffrées et gros fichiers peuvent échapper à une inspection complète. Voir [les cinq verdicts]({{ '/fr/premiers-pas/antivirus/' | relative_url }}).


## Antivirus dans une affaire déjà montée

Dans **Investigation → Affaire en cours → Analyses**, sélectionner **Scan antivirus** puis choisir **Standard** ou **Approfondi**. Vigil vérifie les montages en lecture seule et lance ClamAV, YARA et les contrôles complémentaires sur les supports déjà montés. **Aucun montage ni démontage n'est effectué** dans ce parcours. Les résultats et le rapport consolidé sont associés à l'affaire courante ; le support reste monté à la fin et doit être démonté séparément. Le menu **Actions rapides → Antivirus** conserve son parcours autonome de montage, scan et démontage.


### Présentation des opérations
Les terminaux interactifs compatibles affichent des panneaux Rich et des compteurs actualisés. Les sorties intégrées conservent les événements de progression ; les journaux techniques restent disponibles. Le mode `--verbose` du scan antivirus affiche les résultats détaillés. Le rapport consolidé regroupe les découvertes par fichier, conserve les qualifications et distingue la couverture du verdict. Le logo de l’entité apparaît en grand sur la couverture lorsqu’il est configuré.
