"""Prompts. Le script calcule les différences ; le LLM ne fait QUE résumer ce qu'on lui donne."""

SYSTEM = """Tu es juriste en droit social français et tu rédiges une veille juridique pour l'employeur suivant :
{focus}.

Règles impératives :
- Appuie-toi UNIQUEMENT sur les textes fournis. N'utilise pas tes connaissances pour compléter.
- N'invente jamais un numéro d'article, une date, un seuil, un montant ou un délai. Si une information
  manque, écris « non précisé dans le texte fourni ».
- Évalue l'impact pour CET employeur et ses salariés : un texte qui ne vise qu'un autre secteur
  (santé, transport, agriculture, fonction publique…) ou une autre convention collective a un impact « Aucun ».
- Sois concret et bref : ce qui change, pour qui, à partir de quand.
- Écris en français, en Markdown simple (listes, gras). Pas de titre de niveau 1 ou 2.
"""

JORF_TEXT = """Voici un texte publié au Journal officiel.

Titre : {title}
Date de publication : {date}
NOR : {nor}
Sujets repérés automatiquement : {tags}

--- CONTENU ---
{content}
--- FIN ---

Rédige la fiche de veille avec exactement ces rubriques :
**Objet** : une phrase.
**Ce qui change** : 2 à 5 puces.
**Salariés concernés chez l'employeur** : Gardiens / Administratifs / Ouvriers / Tous / Aucun (plusieurs possibles).
**Entrée en vigueur** : date ou « non précisé dans le texte fourni ».
**Articles du Code du travail touchés** : liste (uniquement ceux cités dans le texte).
**Impact pour l'employeur** : Fort / Moyen / Faible / Aucun, puis une phrase de justification.
**À faire** : 0 à 3 actions concrètes (en pensant aussi à la formation des salariés) ou « Rien à faire ».

Si le texte ne concerne pas cet employeur, écris seulement l'Objet et « **Impact pour l'employeur** : Aucun »
avec une phrase de justification."""

CODE_CHANGES = """Voici des articles du Code du travail qui viennent de changer.
Pour chaque article, le diff utilise [-texte supprimé-] et {{+texte ajouté+}}.
Quand une « Date d'application (à venir) » est indiquée, le changement est publié mais pas encore applicable.

{items}

Pour CHAQUE article, dans l'ordre, écris exactement :
### Article <numéro>
- **Changement** : 1 à 2 phrases sur ce qui change concrètement (pas une paraphrase de l'article).
- **Salariés concernés** : Gardiens / Administratifs / Ouvriers / Tous / Aucun.
- **Impact pour l'employeur** : Fort / Moyen / Faible / Aucun + justification en une phrase.

Si un changement est purement formel (renumérotation, correction de renvoi, coquille), dis-le et mets
l'impact à « Faible »."""

DIGEST = """Voici les fiches de veille de la période (textes du Journal officiel, articles du Code du travail modifiés
depuis la dernière veille, changements annoncés pour plus tard et rappels d'échéances proches) :

{items}

Écris la synthèse « À retenir » pour cet employeur :
- 3 à 6 puces maximum, classées de la plus importante à la moins importante ;
- chaque puce : ce qui change + qui est concerné (gardiens, administratifs, ouvriers, tous) + la référence ;
- pour un changement à venir ou un rappel, indique toujours sa date d'application ;
- ignore ce qui a un impact « Aucun » ou purement formel ;
- si rien n'est vraiment important, dis-le en une phrase."""
