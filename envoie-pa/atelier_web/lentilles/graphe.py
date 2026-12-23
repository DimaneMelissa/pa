"""Lentille 3 — graphe de flot de contrôle simplifié, noyau 1-WL et métriques.

Pour comparer des langages différents sans regex d'algorithmes ni normalisation
de noms, chaque source est réduit à un graphe de flot de contrôle dont les
sommets portent une étiquette opérationnelle abstraite. Deux mesures sont
combinées : un noyau de graphe par raffinement de couleurs 1-WL, et une
distance normalisée entre métriques logicielles (complexité, Halstead,
profondeur, etc.).
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Sequence

from ..domaine import Diagnostic, Document, score_borne
from ..lexing import Jeton, decouper
from . import Lentille
from .outils import extraire_blocs, fenetres_lignes, reduire_carte

_MOTS_BRANCHE = frozenset(
    {"if", "else", "elif", "switch", "case", "default", "?", "unless"}
)
_MOTS_BOUCLE = frozenset({"for", "while", "do", "loop", "until"})
_MOTS_RETOUR = frozenset({"return", "throw", "yield", "break", "continue"})
_MOTS_DEFINITION = frozenset(
    {"def", "class", "function", "struct", "interface", "enum"}
)
_MOTS_TYPE = frozenset(
    {
        "int", "float", "double", "char", "void", "long", "short", "bool",
        "boolean", "String", "var", "let", "const", "auto", "unsigned",
        "signed", "byte", "public", "private", "protected", "static", "final",
    }
)
_OPERATEURS_AFFECTATION = frozenset(
    {"=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "++", "--"}
)


@dataclass(frozen=True)
class Instruction:
    """Un nœud du graphe : une instruction abstraite et sa localisation."""

    etiquette: str
    niveau: int
    debut_ligne: int
    fin_ligne: int
    jetons: tuple[Jeton, ...]


@dataclass(frozen=True)
class GrapheFlot:
    """Graphe orienté étiqueté (sommets = instructions, arêtes = flot)."""

    etiquettes: tuple[str, ...]
    niveaux: tuple[int, ...]
    debut_lignes: tuple[int, ...]
    fin_lignes: tuple[int, ...]
    aretes: tuple[tuple[int, int, str], ...]


def _etiquette(jetons: Sequence[Jeton]) -> str:
    """Classe une instruction dans un vocabulaire indépendant du langage."""
    textes = [j.texte for j in jetons]
    if not textes:
        return "instruction"
    if any(t in _MOTS_BOUCLE for t in textes):
        return "boucle"
    if any(t in _MOTS_BRANCHE for t in textes):
        return "branche"
    if any(t in _MOTS_RETOUR for t in textes):
        return "retour"
    if any(t in _MOTS_DEFINITION for t in textes) or (
        textes[0] in _MOTS_TYPE and "(" in textes
    ):
        return "definition"
    if any(
        j.categorie == "operateur" and j.texte in _OPERATEURS_AFFECTATION
        for j in jetons
    ):
        return "affectation"
    for i, t in enumerate(textes):
        if t == "(" and i > 0 and jetons[i - 1].categorie == "identifiant":
            return "appel"
    if textes[0] in _MOTS_TYPE:
        return "declaration"
    if any(j.categorie == "operateur" for j in jetons):
        return "calcul"
    return "instruction"


def _instructions(document: Document) -> list[Instruction]:
    """Découpe le flux de jetons en instructions avec leur niveau d'imbrication."""
    jetons = decouper(document.texte)
    groupes: list[tuple[list[Jeton], int]] = []

    if document.langage == "python":
        par_ligne: dict[int, list[Jeton]] = defaultdict(list)
        for j in jetons:
            par_ligne[j.ligne].append(j)
        brut: list[tuple[list[Jeton], int]] = []
        for numero in sorted(par_ligne):
            ligne_brute = (
                document.lignes[numero - 1] if 0 < numero <= len(document.lignes) else ""
            )
            developpee = ligne_brute.replace("\t", "    ")
            indentation = len(developpee) - len(developpee.lstrip(" "))
            brut.append((par_ligne[numero], indentation))
        # Convertit les largeurs d'indentation en niveaux 0, 1, 2, ... afin
        # que la profondeur soit comparable entre Python et les langages à accolades.
        paliers = sorted({ind for _, ind in brut})
        rangs = {ind: i for i, ind in enumerate(paliers)}
        groupes = [(grp, rangs[ind]) for grp, ind in brut]
    else:
        courant: list[Jeton] = []
        niveau = 0
        paren = 0
        en_entete_for = False
        niveau_entete = 0

        def _clore() -> None:
            nonlocal courant, en_entete_for
            if courant:
                groupes.append((courant, niveau_entete if en_entete_for else niveau))
            courant = []
            en_entete_for = False

        for j in jetons:
            if j.texte == "{":
                _clore()
                niveau += 1
            elif j.texte == "}":
                _clore()
                niveau = max(0, niveau - 1)
            elif j.texte == "(":
                paren += 1
                courant.append(j)
            elif j.texte == ")":
                paren = max(0, paren - 1)
                courant.append(j)
                if en_entete_for and paren == 0:
                    _clore()
            elif j.texte == ";":
                if en_entete_for and paren > 0:
                    # Les trois parties d'un « for (init; test; pas) » forment
                    # une seule instruction de boucle, comme en Python.
                    courant.append(j)
                else:
                    _clore()
            else:
                if not courant and j.texte == "for":
                    en_entete_for = True
                    niveau_entete = niveau
                courant.append(j)
        _clore()

    return [
        Instruction(
            etiquette=_etiquette(grp),
            niveau=niv,
            debut_ligne=grp[0].ligne,
            fin_ligne=grp[-1].ligne,
            jetons=tuple(grp),
        )
        for grp, niv in groupes
        if grp
    ]


def _graphe_depuis_document(document: Document) -> GrapheFlot:
    # Les en-têtes de classe/fonction sont exclus du graphe : ils décrivent
    # l'emballage du langage, pas le flot de contrôle de l'algorithme.
    inst = [
        n for n in _instructions(document) if n.etiquette != "definition"
    ]
    if not inst:
        inst = [
            Instruction("retour", 0, 1, max(1, len(document.lignes)), ())
        ]
    # Nœud de sortie implicite : les fonctions void en C/Java n'ont pas de
    # « return » explicite, mais possèdent bien une fin de flot.
    if inst[-1].etiquette != "retour":
        derniere_ligne = max(1, len(document.lignes))
        inst.append(Instruction("retour", 0, derniere_ligne, derniere_ligne, ()))

    aretes: list[tuple[int, int, str]] = []
    for i in range(len(inst) - 1):
        aretes.append((i, i + 1, "seq"))
    # Arête de sortie : d'un bloc conditionnel/boucle vers la première
    # instruction dont l'imbrication revient au niveau du bloc ouvrant.
    for i, node in enumerate(inst):
        if node.etiquette not in ("branche", "boucle"):
            continue
        for k in range(i + 1, len(inst)):
            if inst[k].niveau <= node.niveau:
                aretes.append((i, k, "sortie"))
                break
    return GrapheFlot(
        etiquettes=tuple(n.etiquette for n in inst),
        niveaux=tuple(n.niveau for n in inst),
        debut_lignes=tuple(n.debut_ligne for n in inst),
        fin_lignes=tuple(n.fin_ligne for n in inst),
        aretes=tuple(aretes),
    )


def _cosinus_creux(a: Counter[int], b: Counter[int]) -> float:
    if not a or not b:
        return 0.0
    if sum(a.values()) > sum(b.values()):
        a, b = b, a
    produit = sum(v * b.get(k, 0.0) for k, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na == 0 or nb == 0:
        return 0.0
    return score_borne(produit / (na * nb))


def _raffinement_wl(
    ga: GrapheFlot, gb: GrapheFlot, tours: int
) -> tuple[float, dict[int, int], dict[int, int]]:
    """Noyau 1-WL : raffinement conjoint des couleurs des deux graphes.

    Retourne la similarité cosinus des histogrammes de couleurs accumulés sur
    tous les tours, ainsi que la couleur finale de chaque sommet.
    """
    vocabulaire = sorted(set(ga.etiquettes) | set(gb.etiquettes))
    ids_labels = {et: i for i, et in enumerate(vocabulaire)}
    col_a = [ids_labels[e] for e in ga.etiquettes]
    col_b = [ids_labels[e] for e in gb.etiquettes]

    hist_a: Counter[int] = Counter()
    hist_b: Counter[int] = Counter()

    entre_a: list[list[tuple[str, int]]] = [[] for _ in col_a]
    sortie_a: list[list[tuple[str, int]]] = [[] for _ in col_a]
    entre_b: list[list[tuple[str, int]]] = [[] for _ in col_b]
    sortie_b: list[list[tuple[str, int]]] = [[] for _ in col_b]
    for src, dst, etiquette in ga.aretes:
        sortie_a[src].append((etiquette, col_a[dst]))
        entre_a[dst].append((etiquette, col_a[src]))
    for src, dst, etiquette in gb.aretes:
        sortie_b[src].append((etiquette, col_b[dst]))
        entre_b[dst].append((etiquette, col_b[src]))

    for tour in range(tours + 1):
        # Les tours profonds portent l'information de topologie : ils reçoivent
        # un poids croissant afin que les étiquettes seules ne dominent pas.
        poids = float(tour + 1)
        for c in col_a:
            hist_a[c] += poids
        for c in col_b:
            hist_b[c] += poids
        if tour == tours:
            break

        sig_a = [
            (
                col_a[i],
                tuple(sorted(entre_a[i])),
                tuple(sorted(sortie_a[i])),
            )
            for i in range(len(col_a))
        ]
        sig_b = [
            (
                col_b[i],
                tuple(sorted(entre_b[i])),
                tuple(sorted(sortie_b[i])),
            )
            for i in range(len(col_b))
        ]
        correspondances = {
            sig: idx for idx, sig in enumerate(sorted(set(sig_a) | set(sig_b)))
        }
        col_a = [correspondances[s] for s in sig_a]
        col_b = [correspondances[s] for s in sig_b]
        entre_a = [[] for _ in col_a]
        sortie_a = [[] for _ in col_a]
        entre_b = [[] for _ in col_b]
        sortie_b = [[] for _ in col_b]
        for src, dst, etiquette in ga.aretes:
            sortie_a[src].append((etiquette, col_a[dst]))
            entre_a[dst].append((etiquette, col_a[src]))
        for src, dst, etiquette in gb.aretes:
            sortie_b[src].append((etiquette, col_b[dst]))
            entre_b[dst].append((etiquette, col_b[src]))

    return (
        _cosinus_creux(hist_a, hist_b),
        dict(enumerate(col_a)),
        dict(enumerate(col_b)),
    )


def _mesures(document: Document, graphe: GrapheFlot) -> dict[str, float]:
    """Métriques logicielles indépendantes des noms et du langage."""
    jetons = decouper(document.texte)
    total = len(jetons)
    vocabulaire = len({j.texte for j in jetons})
    instructions = _instructions(document)
    comptage = Counter(i.etiquette for i in instructions)
    return {
        "complexite_cyclomatique": float(
            1 + comptage["branche"] + comptage["boucle"]
        ),
        "volume_halstead": float(total * math.log2(vocabulaire + 1)),
        "profondeur_max": float(max((i.niveau for i in instructions), default=0) + 1),
        "instructions": float(len(instructions)),
        "appels": float(comptage["appel"]),
        "densite_operateurs": sum(
            1 for j in jetons if j.categorie == "operateur"
        )
        / max(1, total),
        "diversite_lexicale": vocabulaire / max(1, total),
    }


def _distance_metriques(a: dict[str, float], b: dict[str, float]) -> float:
    """Distance euclidienne normalisée des écarts relatifs, ramenée en similarité."""
    ecarts = []
    for cle in a:
        denom = max(a[cle], b[cle], 1.0)
        ecarts.append(((a[cle] - b[cle]) / denom) ** 2)
    return score_borne(1.0 - math.sqrt(sum(ecarts) / len(ecarts)))


class LentilleGraphe(Lentille):
    nom = "graphe"
    titre = "Flot de contrôle et métriques"
    description = (
        "Graphe de flot de contrôle comparé par noyau 1-WL, complété par "
        "une distance entre métriques logicielles."
    )
    parametres_defaut = {"tours": 3}

    def analyser(
        self,
        reference: Document,
        candidat: Document,
        parametres: dict[str, Any],
    ) -> Diagnostic:
        tours = max(0, min(6, int(parametres.get("tours", 3))))
        ga = _graphe_depuis_document(reference)
        gb = _graphe_depuis_document(candidat)
        noyau_wl, coul_a, coul_b = _raffinement_wl(ga, gb, tours)

        metriques_a = _mesures(reference, ga)
        metriques_b = _mesures(candidat, gb)
        profil = _distance_metriques(metriques_a, metriques_b)
        score = score_borne(0.60 * noyau_wl + 0.40 * profil)

        # Carte de chaleur : part des nœuds d'une fenêtre dont la couleur WL
        # finale existe aussi dans la fenêtre d'en face.
        f_ref = fenetres_lignes(len(reference.lignes), 6, 3)
        f_cand = fenetres_lignes(len(candidat.lignes), 6, 3)
        noeuds_ref = [
            (coul_a[i], ga.debut_lignes[i], ga.fin_lignes[i])
            for i in range(len(ga.etiquettes))
        ]
        noeuds_cand = [
            (coul_b[i], gb.debut_lignes[i], gb.fin_lignes[i])
            for i in range(len(gb.etiquettes))
        ]
        matrice: list[list[float]] = []
        for r_debut, r_fin in f_ref:
            nb_ref = sum(
                1 for _, d, f in noeuds_ref if d <= r_fin and f >= r_debut
            )
            couleurs_ref = {
                c for c, d, f in noeuds_ref if d <= r_fin and f >= r_debut
            }
            ligne: list[float] = []
            for c_debut, c_fin in f_cand:
                couleurs_cand = {
                    c for c, d, f in noeuds_cand if d <= c_fin and f >= c_debut
                }
                nb_cand = sum(
                    1 for _, d, f in noeuds_cand if d <= c_fin and f >= c_debut
                )
                if not nb_ref or not nb_cand:
                    ligne.append(0.0)
                    continue
                part_ref = len(couleurs_ref & couleurs_cand) / len(couleurs_ref)
                part_cand = len(couleurs_ref & couleurs_cand) / len(couleurs_cand)
                ligne.append(score_borne(0.5 * (part_ref + part_cand)))
            matrice.append(ligne)

        blocs = extraire_blocs(
            matrice, f_ref, f_cand, seuil=0.55, origine="couleur WL", limite=12
        )
        explication = (
            f"Noyau de graphe 1-WL ({tours} tours) : {noyau_wl * 100:.1f} % ; "
            f"profil de métriques logicielles : {profil * 100:.1f} %. "
            f"Graphes de {len(ga.etiquettes)} et {len(gb.etiquettes)} nœuds."
        )
        return Diagnostic(
            cle=candidat.cle,
            nom=candidat.nom,
            langage=candidat.langage,
            score=score,
            sous_scores={"noyau_wl": noyau_wl, "profil_metriques": profil},
            explication=explication,
            blocs=blocs,
            carte=reduire_carte(matrice),
        )
