"""Détecteur de similarité entre codes sources.

Trois niveaux cumulatifs :
- niveau 1 : comparaison textuelle ;
- niveau 2 : tokens normalisés, winnowing et Greedy String Tiling ;
- niveau 3 : structure AST abstraite, indépendante du langage.

Le paquet expose une interface commune ``compare(ref, cand, **opts) -> Result``
pour chaque niveau, ainsi que la fonction de classement ``rank``.
"""

from __future__ import annotations

from .models import Match, Result
from .ranking import RankedResult, rank, rank_texts

__all__ = [
    "__version__",
    "Match",
    "Result",
    "RankedResult",
    "rank",
    "rank_texts",
]

__version__ = "0.1.0"


def compare(ref: str, cand: str, level: int = 1, **opts: object) -> Result:
    """Interface commune de comparaison.

    Parameters
    ----------
    ref, cand:
        Contenus sources (et non chemins).
    level:
        Niveau de comparaison : 1, 2 ou 3.
    **opts:
        Options transmises au niveau choisi (``lang``, ``k``, poids, etc.).
    """
    if level == 1:
        from .level1_text import compare as compare_l1

        return compare_l1(ref, cand, **opts)  # type: ignore[arg-type]
    if level == 2:
        from .level2_tokens import compare as compare_l2

        return compare_l2(ref, cand, **opts)  # type: ignore[arg-type]
    if level == 3:
        from .level3_structure import compare as compare_l3

        return compare_l3(ref, cand, **opts)  # type: ignore[arg-type]
    raise ValueError(f"Niveau inconnu : {level!r} (attendu : 1, 2 ou 3)")
