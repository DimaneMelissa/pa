"""Structures de données partagées par tous les niveaux."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable


@dataclass(frozen=True)
class Match:
    """Fragment de code apparié entre la référence et le candidat.

    Les numéros de ligne sont inclusifs et commencent à 1. Ils désignent le
    fichier original (et non le texte prétraité), afin que la visualisation
    puisse colorer directement les sources.
    """

    ref_start: int
    ref_end: int
    cand_start: int
    cand_end: int
    similarity: float = 1.0
    tokens: int = 0
    label: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "ref_start": self.ref_start,
            "ref_end": self.ref_end,
            "cand_start": self.cand_start,
            "cand_end": self.cand_end,
            "similarity": round(self.similarity, 6),
            "tokens": self.tokens,
            "label": self.label,
        }


@dataclass
class Result:
    """Résultat complet d'une comparaison.

    ``score`` est toujours dans [0, 1]. Les détails contiennent les scores
    intermédiaires (utiles pour l'explication et l'export JSON).
    """

    score: float
    matches: list[Match] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.score = max(0.0, min(1.0, float(self.score)))

    @property
    def percent(self) -> float:
        """Score en pourcentage, arrondi à deux décimales."""
        return round(self.score * 100.0, 2)

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": round(self.score, 6),
            "percent": self.percent,
            "matches": [m.to_dict() for m in self.matches],
            "details": self.details,
        }


def clamp01(value: float) -> float:
    """Ramène une valeur dans l'intervalle [0, 1]."""
    return max(0.0, min(1.0, float(value)))


def weighted_average(parts: Iterable[tuple[float, float]]) -> float:
    """Moyenne pondérée robuste à des poids nuls.

    ``parts`` contient des couples ``(valeur, poids)``.
    """
    total_weight = 0.0
    total = 0.0
    for value, weight in parts:
        if weight <= 0:
            continue
        total += clamp01(value) * weight
        total_weight += weight
    if total_weight <= 0:
        return 0.0
    return clamp01(total / total_weight)


def merge_matches(matches: Iterable[Match], *, gap: int = 0) -> list[Match]:
    """Fusionne les fragments qui se chevauchent dans les deux fichiers.

    Les appariements sont triés par position dans la référence puis fusionnés
    si les intervalles de référence *et* du candidat se touchent (ou sont
    séparés d'au plus ``gap`` lignes).
    """
    ordered = sorted(
        matches,
        key=lambda m: (m.ref_start, m.ref_end, m.cand_start, m.cand_end),
    )
    merged: list[Match] = []
    for match in ordered:
        if (
            merged
            and match.ref_start <= merged[-1].ref_end + 1 + gap
            and match.cand_start <= merged[-1].cand_end + 1 + gap
            and match.cand_end >= merged[-1].cand_start - gap
        ):
            prev = merged.pop()
            best_similarity = max(prev.similarity, match.similarity)
            merged.append(
                Match(
                    ref_start=min(prev.ref_start, match.ref_start),
                    ref_end=max(prev.ref_end, match.ref_end),
                    cand_start=min(prev.cand_start, match.cand_start),
                    cand_end=max(prev.cand_end, match.cand_end),
                    similarity=best_similarity,
                    tokens=prev.tokens + match.tokens,
                    label=prev.label or match.label,
                )
            )
        else:
            merged.append(match)
    return merged
