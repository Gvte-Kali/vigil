---
layout: reference
title: "Lire et exporter un rapport"
permalink: /fr/premiers-pas/rapports/
translation_key: premiers-pas-rapports
nav_order: 4
parent: "Premiers pas"
---
# Lire et exporter un rapport

1. **Contexte :** identifier le support, l'opérateur, l'affaire ou la session et la date.
2. **Périmètre :** vérifier le profil, les moteurs réellement exécutés et les fichiers ignorés.
3. **Verdict :** distinguer absence de menace, suspicion, détection et analyse incomplète.
4. **Traçabilité :** conserver PDF, JSON, journaux et empreintes lorsque disponibles.

Les PDF sont généralement sous `/opt/vigil/rapports` sur une installation système ; certains sont rattachés aux affaires. Le mode utilisateur peut employer XDG.

Pour exporter une affaire, consulter `vigil cases export --help` ; pour vérifier l'archive, `vigil cases verify-archive --help`. Un SHA-256 démontre une égalité de contenu par comparaison, pas son origine.

Voir [Rapports et exports]({{ '/fr/fonctions/rapports/' | relative_url }}).
