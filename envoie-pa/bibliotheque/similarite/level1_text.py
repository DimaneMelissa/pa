"""Niveau 1 — comparaison textuelle.

Trois métriques complémentaires sont combinées :

1. ``difflib.SequenceMatcher.ratio`` au niveau des lignes ;
2. similarité de Jaccard sur les n-grammes de mots (repli sur les n-grammes
   de caractères pour les codes très courts) ;
3. distance de Levenshtein normalisée sur le texte prétraité.

Le score final est une moyenne pondérée configurable.
"""

from __future__ import annotations

import difflib
import re
from collections import Counter
from typing import Iterable, Mapping

from .models import Match, Result, clamp01, weighted_average
from .preprocess import normalized_text, numbered_lines

DEFAULT_WEIGHTS: dict[str, float] = {
    "difflib": 0.50,
    "jaccard": 0.30,
    "levenshtein": 0.20,
}

_WORD_RE = re.compile(r"[A-Za-z_]\w*|\d+|[^\s]")

# Au-delà de ce produit de longueurs, la DP de Levenshtein complète serait
# trop coûteuse : on utilise alors SequenceMatcher comme approximation.
_LEVENSHTEIN_LIMIT = 4_000_000


def _validate_weights(weights: Mapping[str, float] | None) -> dict[str, float]:
    chosen = dict(DEFAULT_WEIGHTS if weights is None else weights)
    unknown = set(chosen) - set(DEFAULT_WEIGHTS)
    if unknown:
        raise ValueError(f"Poids inconnus : {sorted(unknown)}")
    for key in DEFAULT_WEIGHTS:
        chosen.setdefault(key, 0.0)
        if chosen[key] < 0:
            raise ValueError(f"Le poids {key!r} doit être positif ou nul")
    if sum(chosen.values()) <= 0:
        raise ValueError("La somme des poids doit être strictement positive")
    return chosen


def _ngrams(items: list[str], n: int) -> Counter[tuple[str, ...]]:
    if n <= 0:
        raise ValueError("n doit être supérieur à 0")
    if len(items) < n:
        return Counter()
    return Counter(tuple(items[i : i + n]) for i in range(len(items) - n + 1))


def jaccard_ngrams(ref: str, cand: str, n: int = 3, *, mode: str = "words") -> float:
    """Similarité de Jaccard sur des n-grammes de mots ou de caractères.

    La similarité est symétrique. Deux textes vides valent 1 ; un texte vide
    face à un texte non vide vaut 0.
    """
    if not ref.strip() and not cand.strip():
        return 1.0
    if not ref.strip() or not cand.strip():
        return 0.0
    if mode not in {"words", "chars"}:
        raise ValueError("mode doit être 'words' ou 'chars'")

    if mode == "words":
        ref_items = _WORD_RE.findall(ref)
        cand_items = _WORD_RE.findall(cand)
    else:
        ref_items = list(ref)
        cand_items = list(cand)

    ref_grams = _ngrams(ref_items, n)
    cand_grams = _ngrams(cand_items, n)
    if not ref_grams or not cand_grams:
        return 1.0 if ref_items == cand_items else 0.0

    intersection = sum((ref_grams & cand_grams).values())
    union = sum((ref_grams | cand_grams).values())
    return 1.0 if union == 0 else intersection / union


def levenshtein_distance(a: str, b: str) -> int:
    """Distance d'édition classique (mémoire O(min(n, m)))."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, start=1):
        current = [i]
        for j, char_b in enumerate(b, start=1):
            insert = current[j - 1] + 1
            delete = previous[j] + 1
            substitute = previous[j - 1] + (char_a != char_b)
            current.append(min(insert, delete, substitute))
        previous = current
    return previous[-1]


def normalized_levenshtein(a: str, b: str) -> float:
    """Similarité de Levenshtein normalisée dans [0, 1]."""
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    # Approximation pour les très gros fichiers : le ratio difflib partage la
    # même intuition (1 - distance normalisée) et reste déterministe.
    if len(a) * len(b) > _LEVENSHTEIN_LIMIT:
        return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
    distance = levenshtein_distance(a, b)
    return clamp01(1.0 - distance / max(len(a), len(b)))


def _line_matches(
    ref_numbered: list[tuple[int, str]],
    cand_numbered: list[tuple[int, str]],
    *,
    ignore_blank: bool,
) -> list[Match]:
    ref_lines = [line for _, line in ref_numbered]
    cand_lines = [line for _, line in cand_numbered]
    matcher = difflib.SequenceMatcher(None, ref_lines, cand_lines, autojunk=False)
    matches: list[Match] = []
    for block in matcher.get_matching_blocks():
        if block.size == 0:
            continue
        ref_start = ref_numbered[block.a][0]
        ref_end = ref_numbered[block.a + block.size - 1][0]
        cand_start = cand_numbered[block.b][0]
        cand_end = cand_numbered[block.b + block.size - 1][0]
        matches.append(
            Match(
                ref_start=ref_start,
                ref_end=ref_end,
                cand_start=cand_start,
                cand_end=cand_end,
                similarity=1.0,
                tokens=block.size,
                label="lignes identiques",
            )
        )
    if ignore_blank and not matches and not ref_lines and not cand_lines:
        return []
    return matches


def compare(
    ref: str,
    cand: str,
    *,
    language: str | None = None,
    lang: str | None = None,
    language_ref: str | None = None,
    language_cand: str | None = None,
    weights: Mapping[str, float] | None = None,
    ngram_size: int = 3,
    ignore_comments: bool = False,
    ignore_blank: bool = True,
) -> Result:
    """Compare deux sources au niveau textuel.

    Parameters
    ----------
    ref, cand:
        Contenus des fichiers.
    language / lang:
        Langage utilisé pour supprimer correctement les commentaires.
    weights:
        Poids des trois métriques (``difflib``, ``jaccard``, ``levenshtein``).
    ngram_size:
        Taille des n-grammes de mots (3 par défaut).
    ignore_comments:
        Si vrai, les commentaires sont retirés avant comparaison.
    ignore_blank:
        Si vrai, les lignes vides sont ignorées.
    """
    # ``language_ref`` / ``language_cand`` sont fournis par le classement ;
    # les commentaires de chaque fichier sont supprimés avec son propre lexer.
    language = language or lang or language_ref or language_cand
    chosen_weights = _validate_weights(weights)

    ref_numbered = numbered_lines(
        ref,
        language=language,
        ignore_comments=ignore_comments,
        ignore_blank=ignore_blank,
    )
    cand_numbered = numbered_lines(
        cand,
        language=language,
        ignore_comments=ignore_comments,
        ignore_blank=ignore_blank,
    )
    ref_lines = [line for _, line in ref_numbered]
    cand_lines = [line for _, line in cand_numbered]

    if not ref_lines and not cand_lines:
        return Result(
            score=1.0,
            matches=[],
            details={
                "level": 1,
                "metrics": {"difflib": 1.0, "jaccard": 1.0, "levenshtein": 1.0},
                "weights": chosen_weights,
                "ref_lines": 0,
                "cand_lines": 0,
                "note": "deux fichiers vides",
            },
        )
    if not ref_lines or not cand_lines:
        return Result(
            score=0.0,
            matches=[],
            details={
                "level": 1,
                "metrics": {"difflib": 0.0, "jaccard": 0.0, "levenshtein": 0.0},
                "weights": chosen_weights,
                "ref_lines": len(ref_lines),
                "cand_lines": len(cand_lines),
                "note": "un fichier est vide",
            },
        )

    ref_text = "\n".join(ref_lines)
    cand_text = "\n".join(cand_lines)

    difflib_score = difflib.SequenceMatcher(
        None, ref_lines, cand_lines, autojunk=False
    ).ratio()
    jaccard_score = jaccard_ngrams(ref_text, cand_text, n=ngram_size, mode="words")
    if jaccard_score == 0.0 and len(ref_lines) < 2 and len(cand_lines) < 2:
        # Très courts extraits : les n-grammes de mots n'existent pas.
        jaccard_score = jaccard_ngrams(ref_text, cand_text, n=2, mode="chars")
    levenshtein_score = normalized_levenshtein(ref_text, cand_text)

    metrics = {
        "difflib": clamp01(difflib_score),
        "jaccard": clamp01(jaccard_score),
        "levenshtein": clamp01(levenshtein_score),
    }
    score = weighted_average(
        ((metrics[name], chosen_weights[name]) for name in chosen_weights)
    )
    matches = _line_matches(ref_numbered, cand_numbered, ignore_blank=ignore_blank)

    return Result(
        score=score,
        matches=matches,
        details={
            "level": 1,
            "metrics": {key: round(value, 6) for key, value in metrics.items()},
            "weights": chosen_weights,
            "ngram_size": ngram_size,
            "ignore_comments": ignore_comments,
            "ref_lines": len(ref_lines),
            "cand_lines": len(cand_lines),
            "matched_line_blocks": len(matches),
        },
    )


__all__ = [
    "DEFAULT_WEIGHTS",
    "compare",
    "jaccard_ngrams",
    "levenshtein_distance",
    "normalized_levenshtein",
]
