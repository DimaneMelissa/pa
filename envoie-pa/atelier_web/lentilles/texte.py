"""Lentille 1 — empreinte textuelle par TF-IDF et cosinus sur shingles de caractères.

Aucun SequenceMatcher, LCS ni Levenshtein n'est utilisé : la ressemblance est
estimée par l'angle entre deux vecteurs creux de shingles de caractères, puis
localisée par une matrice de cosinus entre fenêtres de lignes.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Sequence

from ..domaine import Diagnostic, Document, score_borne
from ..lexing import masquer_commentaires
from . import Lentille
from .outils import extraire_blocs, fenetres_lignes, reduire_carte


def _shingles(texte: str, taille: int) -> Counter[str]:
    """Compte les sous-chaînes de longueur ``taille`` après retrait des blancs."""
    compact = "".join(texte.split())
    if len(compact) < taille:
        return Counter({compact: 1}) if compact else Counter()
    return Counter(compact[i : i + taille] for i in range(len(compact) - taille + 1))


def _idf_paire(tf_ref: Counter[str], tf_cand: Counter[str]) -> dict[str, float]:
    """IDF lissé calculé sur la paire de documents comparés."""
    vocabulaire = set(tf_ref) | set(tf_cand)
    return {
        mot: math.log(3.0 / (1.0 + int(mot in tf_ref) + int(mot in tf_cand))) + 1.0
        for mot in vocabulaire
    }


def _vecteur(tf: Counter[str], idf: dict[str, float]) -> dict[str, float]:
    """Vecteur TF-IDF creux, normalisé à la norme L2 unitaire."""
    total = sum(n for n in tf.values())
    if total == 0:
        return {}
    vecteur = {
        mot: (compte / total) * idf.get(mot, 1.0)
        for mot, compte in tf.items()
        if mot in idf
    }
    norme = math.sqrt(sum(v * v for v in vecteur.values()))
    if norme == 0:
        return {}
    return {mot: v / norme for mot, v in vecteur.items()}


def _cosinus(a: dict[str, float], b: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    return score_borne(sum(valeur * b.get(mot, 0.0) for mot, valeur in a.items()))


def _lignes_propres(document: Document) -> list[str]:
    return masquer_commentaires("\n".join(document.lignes)).split("\n")


def _fenetre_tf(
    lignes: Sequence[str], debut: int, fin: int, taille: int
) -> Counter[str]:
    extrait = "\n".join(lignes[debut - 1 : fin])
    return _shingles(extrait, taille)


class LentilleTexte(Lentille):
    nom = "texte"
    titre = "Empreinte textuelle"
    description = (
        "TF-IDF + cosinus sur des shingles de caractères, avec carte de "
        "chaleur par fenêtres de lignes."
    )
    parametres_defaut = {"shingle": 5, "fenetre": 6, "pas": 3}

    def analyser(
        self,
        reference: Document,
        candidat: Document,
        parametres: dict[str, Any],
    ) -> Diagnostic:
        taille = max(2, int(parametres.get("shingle", 5)))
        fenetre = max(2, int(parametres.get("fenetre", 6)))
        pas = max(1, int(parametres.get("pas", 3)))

        tf_ref = _shingles(masquer_commentaires(reference.texte), taille)
        tf_cand = _shingles(masquer_commentaires(candidat.texte), taille)
        idf = _idf_paire(tf_ref, tf_cand)
        cosinus_global = _cosinus(_vecteur(tf_ref, idf), _vecteur(tf_cand, idf))

        lignes_ref = _lignes_propres(reference)
        lignes_cand = _lignes_propres(candidat)
        f_ref = fenetres_lignes(len(lignes_ref), fenetre, pas)
        f_cand = fenetres_lignes(len(lignes_cand), fenetre, pas)

        vecteurs_ref = [
            _vecteur(_fenetre_tf(lignes_ref, a, b, taille), idf) for a, b in f_ref
        ]
        vecteurs_cand = [
            _vecteur(_fenetre_tf(lignes_cand, a, b, taille), idf) for a, b in f_cand
        ]
        matrice = [
            [_cosinus(vr, vc) for vc in vecteurs_cand] for vr in vecteurs_ref
        ]

        meilleurs = [max(ligne) if ligne else 0.0 for ligne in matrice]
        couverture = sum(v >= 0.40 for v in meilleurs) / len(meilleurs) if meilleurs else 0.0
        score = score_borne(0.72 * cosinus_global + 0.28 * couverture)

        blocs = extraire_blocs(
            matrice, f_ref, f_cand, seuil=0.45, origine="fenêtre TF-IDF"
        )
        explication = (
            f"Cosinus des empreintes de caractères : {cosinus_global * 100:.1f} %. "
            f"{len(blocs)} zone(s) de lignes dépassent le seuil de 45 % ; "
            f"{couverture * 100:.0f} % des fenêtres de la référence ont une "
            "correspondance."
        )
        return Diagnostic(
            cle=candidat.cle,
            nom=candidat.nom,
            langage=candidat.langage,
            score=score,
            sous_scores={
                "cosinus_global": cosinus_global,
                "couverture_fenetres": couverture,
            },
            explication=explication,
            blocs=blocs,
            carte=reduire_carte(matrice),
        )

