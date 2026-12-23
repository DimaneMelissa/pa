"""Analyse lexicale légère, indépendante de Pygments et sans normalisation de tokens.

Les lexèmes sont conservés *tels quels* (identifiants et littéraux non remplaçés
par des étiquettes génériques). Seuls les blancs et les commentaires sont écartés,
tout en conservant les numéros de ligne d'origine pour la localisation des blocs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_MOTIFS = re.compile(
    r"""
    (?P<triple>\"\"\"[\s\S]*?\"\"\"|'''[\s\S]*?''')
  | (?P<comment_bloc>/\*[\s\S]*?\*/)
  | (?P<comment_ligne>\#[^\n]*|//[^\n]*)
  | (?P<chaine>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\\n])*`)
  | (?P<nombre>\b0[xX][0-9a-fA-F]+\b|\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b)
  | (?P<identifiant>[A-Za-z_$][A-Za-z0-9_$]*)
  | (?P<operateur>[-+*/%=<>!&|^~?:]+)
  | (?P<ponctuation>[()\[\]{},;.])
  | (?P<autre>[^\s])
    """,
    re.VERBOSE,
)

_CATEGORIES = {
    "triple": "litteral",
    "chaine": "litteral",
    "nombre": "litteral",
    "identifiant": "identifiant",
    "operateur": "operateur",
    "ponctuation": "ponctuation",
    "autre": "ponctuation",
}


@dataclass(frozen=True)
class Jeton:
    """Un lexème brut et sa position dans le fichier original."""

    texte: str
    categorie: str
    ligne: int
    colonne: int


def decouper(texte: str) -> tuple[Jeton, ...]:
    """Découpe un source en jetons bruts, commentaires exclus."""
    jetons: list[Jeton] = []
    ligne = 1
    colonne = 1
    position = 0

    for correspondance in _MOTIFS.finditer(texte):
        debut, fin = correspondance.span()
        # Les caractères entre deux correspondances sont des blancs.
        blancs = texte[position:debut]
        sauts = blancs.count("\n")
        if sauts:
            ligne += sauts
            colonne = len(blancs) - blancs.rfind("\n")
        else:
            colonne += len(blancs)

        genre = correspondance.lastgroup or "autre"
        if genre not in ("comment_bloc", "comment_ligne"):
            jetons.append(
                Jeton(
                    texte=correspondance.group(),
                    categorie=_CATEGORIES[genre],
                    ligne=ligne,
                    colonne=colonne,
                )
            )

        morceau = correspondance.group()
        sauts = morceau.count("\n")
        if sauts:
            ligne += sauts
            colonne = len(morceau) - morceau.rfind("\n")
        else:
            colonne += len(morceau)
        position = fin

    return tuple(jetons)


def masquer_commentaires(texte: str) -> str:
    """Remplace les commentaires par des espaces en préservant les sauts de ligne."""
    morceaux: list[str] = []
    position = 0
    for correspondance in _MOTIFS.finditer(texte):
        genre = correspondance.lastgroup
        if genre not in ("comment_bloc", "comment_ligne"):
            continue
        debut, fin = correspondance.span()
        morceaux.append(texte[position:debut])
        morceaux.append(
            "".join("\n" if c == "\n" else " " for c in correspondance.group())
        )
        position = fin
    morceaux.append(texte[position:])
    return "".join(morceaux)
