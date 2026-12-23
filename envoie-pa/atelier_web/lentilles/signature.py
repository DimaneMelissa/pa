"""Lentille 2 — MinHash + LSH et segments communs par Rabin-Karp.

Les jetons bruts (sans normalisation ID/NUM/STR) servent à construire des
shingles ordonnés de jetons. MinHash estime la ressemblance de ces ensembles
par similarité de Hamming entre signatures ; le LSH compte les collisions de
bandes ; Rabin-Karp localise les segments de jetons réellement identiques.
"""

from __future__ import annotations

import hashlib
import random
from typing import Any, Sequence

from ..domaine import BlocCommun, Diagnostic, Document, score_borne
from ..lexing import Jeton, decouper
from . import Lentille
from .outils import extraire_blocs, fenetres_lignes, reduire_carte

_PREMIER = (1 << 61) - 1  # nombre premier de Mersenne
_BASE = 1315423911


def _empreinte(morceau: str) -> int:
    return int.from_bytes(
        hashlib.blake2b(morceau.encode("utf-8"), digest_size=8).digest(), "big"
    )


def _jetons_vers_ids(jetons: Sequence[Jeton]) -> list[int]:
    return [_empreinte(j.texte) for j in jetons]


def _forme(jeton: Jeton) -> str:
    """Signature morphologique d'un lexème : casse et classe de longueur.

    Contrairement à une normalisation en catégories fixes (ID/NUM/STR), on
    conserve la taille approximative et la casse initiale : deux identifiants
    de même allure produisent la même forme, sans effacer toute information.
    """
    texte = jeton.texte
    if jeton.categorie == "litteral":
        return "#" + str(min(9, len(texte)))
    if jeton.categorie == "identifiant":
        return ("M" if texte[0].isupper() else "m") + str(min(9, len(texte)))
    return texte


def _shingles_de_formes(jetons: Sequence[Jeton], taille: int) -> set[int]:
    formes = [_forme(j) for j in jetons]
    if len(formes) < taille:
        return {_empreinte(" ".join(formes))} if formes else set()
    return {
        _empreinte(" ".join(formes[i : i + taille]))
        for i in range(len(formes) - taille + 1)
    }


def _shingles_de_jetons(jetons: Sequence[Jeton], taille: int) -> set[int]:
    """Ensemble des empreintes des shingles ordonnés de ``taille`` jetons."""
    textes = [j.texte for j in jetons]
    if len(textes) < taille:
        return {_empreinte(" ".join(textes))} if textes else set()
    return {
        _empreinte(" ".join(textes[i : i + taille]))
        for i in range(len(textes) - taille + 1)
    }


def _permutations(nombre: int, graine: int) -> list[tuple[int, int]]:
    """Famille de fonctions de hachage universelles (a*x + b) mod p."""
    generateur = random.Random(graine)
    return [
        (generateur.randrange(1, _PREMIER), generateur.randrange(0, _PREMIER))
        for _ in range(nombre)
    ]


def _signature_minhash(
    shingles: set[int], permutations: Sequence[tuple[int, int]]
) -> tuple[int, ...]:
    if not shingles:
        return tuple(_PREMIER for _ in permutations)
    return tuple(
        min((a * x + b) % _PREMIER for x in shingles) for a, b in permutations
    )


def _hamming_similarity(a: Sequence[int], b: Sequence[int]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return score_borne(sum(x == y for x, y in zip(a, b)) / len(a))


def _collisions_lsh(
    a: Sequence[int], b: Sequence[int], bandes: int
) -> float:
    """Part de bandes dont les tuples de lignes MinHash sont identiques."""
    if not a or len(a) != len(b) or bandes <= 0:
        return 0.0
    r = max(1, len(a) // bandes)
    effective = min(bandes, len(a) // r)
    if effective == 0:
        return 0.0
    egales = 0
    for k in range(effective):
        if tuple(a[k * r : (k + 1) * r]) == tuple(b[k * r : (k + 1) * r]):
            egales += 1
    return egales / effective


def _rabin_karp_segments(
    ids_ref: Sequence[int], ids_cand: Sequence[int], longueur: int
) -> list[tuple[int, int, int, int]]:
    """Cherche les segments identiques de ``longueur`` jetons au minimum.

    Retourne des quadruplets (debut_ref, fin_ref, debut_cand, fin_cand)
    en indices de jetons, 0-based inclusifs.
    """
    longueur = max(2, longueur)
    if len(ids_ref) < longueur or len(ids_cand) < longueur:
        return []

    puissance = pow(_BASE, longueur - 1, _PREMIER)
    index_ref: dict[int, list[int]] = {}
    empreinte = 0
    for i in range(longueur):
        empreinte = (empreinte * _BASE + ids_ref[i]) % _PREMIER
    index_ref.setdefault(empreinte, []).append(0)

    for i in range(longueur, len(ids_ref)):
        empreinte = (
            (empreinte - ids_ref[i - longueur] * puissance) * _BASE + ids_ref[i]
        ) % _PREMIER
        index_ref.setdefault(empreinte, []).append(i - longueur + 1)

    trouvés: set[tuple[int, int, int, int]] = set()
    empreinte = 0
    for j in range(longueur):
        empreinte = (empreinte * _BASE + ids_cand[j]) % _PREMIER
    positions = list(index_ref.get(empreinte, ()))
    if positions:
        candidats = [(j - longueur + 1, j, p) for p in positions]
        trouvés.update(_verifier(candidats, ids_ref, ids_cand, longueur))

    for j in range(longueur, len(ids_cand)):
        empreinte = (
            (empreinte - ids_cand[j - longueur] * puissance) * _BASE + ids_cand[j]
        ) % _PREMIER
        positions = index_ref.get(empreinte)
        if not positions:
            continue
        debut_cand = j - longueur + 1
        trouvés.update(
            _verifier(
                [(debut_cand, j, p) for p in positions],
                ids_ref,
                ids_cand,
                longueur,
            )
        )

    # On garde les segments maximaux non chevauchants, les plus longs d'abord.
    segmentset = sorted(
        trouvés, key=lambda s: (-(s[1] - s[0]), s[2], s[0])
    )
    retenus: list[tuple[int, int, int, int]] = []
    pris_ref: list[tuple[int, int]] = []
    pris_cand: list[tuple[int, int]] = []
    for seg in segmentset:
        a, b, c, d = seg
        if any(a <= y and x <= b for x, y in pris_ref):
            continue
        if any(c <= y and x <= d for x, y in pris_cand):
            continue
        retenus.append(seg)
        pris_ref.append((a, b))
        pris_cand.append((c, d))
    return retenus[:20]


def _verifier(
    candidats: Sequence[tuple[int, int, int]],
    ids_ref: Sequence[int],
    ids_cand: Sequence[int],
    longueur: int,
) -> list[tuple[int, int, int, int]]:
    """Confirme une collision de hachage puis prolonge le segment à gauche/droite."""
    resultats: list[tuple[int, int, int, int]] = []
    for debut_cand, fin_cand, debut_ref in candidats:
        if debut_ref < 0 or debut_cand < 0:
            continue
        if debut_ref + longueur > len(ids_ref):
            continue
        if ids_ref[debut_ref : debut_ref + longueur] != ids_cand[
            debut_cand : debut_cand + longueur
        ]:
            continue
        gauche = 0
        while (
            debut_ref - gauche > 0
            and debut_cand - gauche > 0
            and ids_ref[debut_ref - gauche - 1]
            == ids_cand[debut_cand - gauche - 1]
        ):
            gauche += 1
        droite = longueur
        while (
            debut_ref + droite < len(ids_ref)
            and debut_cand + droite < len(ids_cand)
            and ids_ref[debut_ref + droite] == ids_cand[debut_cand + droite]
        ):
            droite += 1
        resultats.append(
            (debut_ref - gauche, debut_ref + droite - 1,
             debut_cand - gauche, debut_cand + droite - 1)
        )
    return resultats


def _lignes_de(jetons: Sequence[Jeton], debut: int, fin: int) -> tuple[int, int]:
    return (jetons[debut].ligne, jetons[fin].ligne)


class LentilleSignature(Lentille):
    nom = "signature"
    titre = "Signature lexicale"
    description = (
        "MinHash + LSH sur shingles de jetons bruts et de formes morphologiques, "
        "avec segments identiques localisés par Rabin-Karp."
    )
    parametres_defaut = {
        "shingle": 4,
        "permutations": 128,
        "bandes": 32,
        "segment": 8,
    }

    def analyser(
        self,
        reference: Document,
        candidat: Document,
        parametres: dict[str, Any],
    ) -> Diagnostic:
        taille = max(1, int(parametres.get("shingle", 4)))
        m = max(16, int(parametres.get("permutations", 128)))
        bandes = max(1, int(parametres.get("bandes", 32)))
        seuil_segment = max(2, int(parametres.get("segment", 8)))

        j_ref = decouper(reference.texte)
        j_cand = decouper(candidat.texte)
        perms = _permutations(m, graine=20261223)
        perms_fenetre = perms[:32]

        sig_ref = _signature_minhash(_shingles_de_jetons(j_ref, taille), perms)
        sig_cand = _signature_minhash(_shingles_de_jetons(j_cand, taille), perms)
        minhash_score = _hamming_similarity(sig_ref, sig_cand)
        lsh_score = _collisions_lsh(sig_ref, sig_cand, bandes)

        perms_forme = _permutations(64, graine=77123)
        forme_ref = _signature_minhash(_shingles_de_formes(j_ref, taille), perms_forme)
        forme_cand = _signature_minhash(
            _shingles_de_formes(j_cand, taille), perms_forme
        )
        forme_score = _hamming_similarity(forme_ref, forme_cand)

        ids_ref = _jetons_vers_ids(j_ref)
        ids_cand = _jetons_vers_ids(j_cand)
        segments = _rabin_karp_segments(ids_ref, ids_cand, seuil_segment)
        couverture = (
            sum(b - a + 1 for a, b, _, _ in segments) / len(ids_ref)
            if ids_ref
            else 0.0
        )
        couverture = score_borne(couverture)
        score = score_borne(
            0.50 * minhash_score
            + 0.10 * lsh_score
            + 0.20 * couverture
            + 0.20 * forme_score
        )

        # Carte de chaleur : similarité MinHash entre fenêtres de lignes.
        f_ref = fenetres_lignes(len(reference.lignes), 6, 3)
        f_cand = fenetres_lignes(len(candidat.lignes), 6, 3)
        sigs_ref = [
            _signature_minhash(
                _shingles_de_jetons(
                    [t for t in j_ref if a <= t.ligne <= b], taille
                ),
                perms_fenetre,
            )
            for a, b in f_ref
        ]
        sigs_cand = [
            _signature_minhash(
                _shingles_de_jetons(
                    [t for t in j_cand if a <= t.ligne <= b], taille
                ),
                perms_fenetre,
            )
            for a, b in f_cand
        ]
        matrice = [
            [_hamming_similarity(sr, sc) for sc in sigs_cand] for sr in sigs_ref
        ]

        blocs: list[BlocCommun] = []
        for a, b, c, d in segments:
            lref = _lignes_de(j_ref, a, b)
            lcand = _lignes_de(j_cand, c, d)
            blocs.append(
                BlocCommun(
                    debut_ref=lref[0],
                    fin_ref=lref[1],
                    debut_cand=lcand[0],
                    fin_cand=lcand[1],
                    intensite=1.0,
                    origine="segment Rabin-Karp",
                )
            )
        fenetre_blocs = extraire_blocs(
            matrice, f_ref, f_cand, seuil=0.35, origine="fenêtre MinHash", limite=12
        )
        for bloc in fenetre_blocs:
            if len(blocs) >= 12:
                break
            chevauche = any(
                (bloc.debut_ref <= x.fin_ref and x.debut_ref <= bloc.fin_ref)
                or (bloc.debut_cand <= x.fin_cand and x.debut_cand <= bloc.fin_cand)
                for x in blocs
            )
            if not chevauche:
                blocs.append(bloc)
        blocs.sort(key=lambda b: b.debut_ref)

        explication = (
            f"Estimation MinHash (Hamming sur {m} permutations) : "
            f"{minhash_score * 100:.1f} % ; forme morphologique : "
            f"{forme_score * 100:.1f} % ; {lsh_score * 100:.0f} % des bandes "
            f"LSH entrent en collision ; {len(segments)} segment(s) commun(s) "
            f"d'au moins {seuil_segment} jetons couvrent "
            f"{couverture * 100:.1f} % de la référence."
        )
        return Diagnostic(
            cle=candidat.cle,
            nom=candidat.nom,
            langage=candidat.langage,
            score=score,
            sous_scores={
                "signature_minhash": minhash_score,
                "forme_morphologique": forme_score,
                "collision_lsh": lsh_score,
                "couverture_rabin_karp": couverture,
            },
            explication=explication,
            blocs=blocs,
            carte=reduire_carte(matrice),
        )
