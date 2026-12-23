"""Fonctions auxiliaires communes aux lentilles (fenêtres et cartes de chaleur)."""

from __future__ import annotations

from typing import Sequence

from ..domaine import BlocCommun


def fenetres_lignes(
    nombre_de_lignes: int, taille: int, pas: int
) -> list[tuple[int, int]]:
    """Découpe un fichier en fenêtres de lignes 1-based inclusives et chevauchantes."""
    total = max(1, nombre_de_lignes)
    taille = max(1, taille)
    pas = max(1, pas)
    if total <= taille:
        return [(1, total)]
    resultat: list[tuple[int, int]] = []
    debut = 1
    while debut <= total:
        fin = min(total, debut + taille - 1)
        resultat.append((debut, fin))
        if fin == total:
            break
        debut += pas
    return resultat


def extraire_blocs(
    matrice: Sequence[Sequence[float]],
    fenetres_ref: Sequence[tuple[int, int]],
    fenetres_cand: Sequence[tuple[int, int]],
    seuil: float,
    origine: str,
    limite: int = 12,
) -> list[BlocCommun]:
    """Sélectionne les meilleures cellules non chevauchantes d'une matrice.

    Il ne s'agit pas d'un pavage de tokens : on classe simplement les cellules
    par intensité décroissante et l'on refuse celles dont les intervalles de
    lignes recoupent un bloc déjà retenu.
    """
    candidats: list[tuple[float, int, int]] = []
    for i, ligne in enumerate(matrice):
        for j, valeur in enumerate(ligne):
            if i < len(fenetres_ref) and j < len(fenetres_cand) and valeur >= seuil:
                candidats.append((float(valeur), i, j))
    candidats.sort(key=lambda item: (-item[0], item[1], item[2]))

    blocs: list[BlocCommun] = []
    ref_pris: list[tuple[int, int]] = []
    cand_pris: list[tuple[int, int]] = []
    for valeur, i, j in candidats:
        r = fenetres_ref[i]
        c = fenetres_cand[j]
        if any(_chevauvre(r, p) for p in ref_pris):
            continue
        if any(_chevauvre(c, p) for p in cand_pris):
            continue
        blocs.append(
            BlocCommun(
                debut_ref=r[0],
                fin_ref=r[1],
                debut_cand=c[0],
                fin_cand=c[1],
                intensite=valeur,
                origine=origine,
            )
        )
        ref_pris.append(r)
        cand_pris.append(c)
        if len(blocs) >= limite:
            break
    blocs.sort(key=lambda b: b.debut_ref)
    return blocs


def _chevauvre(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] <= b[1] and b[0] <= a[1]


def reduire_carte(
    matrice: Sequence[Sequence[float]], maximum: int = 20
) -> list[list[float]]:
    """Réduit une matrice par moyenne de blocs pour un affichage compact."""
    if not matrice or not matrice[0]:
        return []
    haut = len(matrice)
    largeur = len(matrice[0])
    if haut <= maximum and largeur <= maximum:
        return [[float(v) for v in ligne] for ligne in matrice]

    pas_h = max(1, (haut + maximum - 1) // maximum)
    pas_l = max(1, (largeur + maximum - 1) // maximum)
    carte: list[list[float]] = []
    for i in range(0, haut, pas_h):
        ligne_reduite: list[float] = []
        for j in range(0, largeur, pas_l):
            valeurs = [
                matrice[x][y]
                for x in range(i, min(haut, i + pas_h))
                for y in range(j, min(largeur, j + pas_l))
            ]
            ligne_reduite.append(sum(valeurs) / len(valeurs))
        carte.append(ligne_reduite)
    return carte
