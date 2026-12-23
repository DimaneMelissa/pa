"""Registre des lentilles : chaque stratégie est un plugin interchangeable."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ..domaine import Diagnostic, Document


class Lentille(ABC):
    """Contrat commun à toutes les stratégies de comparaison."""

    nom: str
    titre: str
    description: str
    parametres_defaut: dict[str, Any]

    @abstractmethod
    def analyser(
        self,
        reference: Document,
        candidat: Document,
        parametres: dict[str, Any],
    ) -> Diagnostic:
        """Compare deux documents et renvoie un diagnostic détaillé."""


def _registry() -> dict[str, Lentille]:
    # Import paresseux : évite les cycles et garde le registre extensible.
    from .graphe import LentilleGraphe
    from .signature import LentilleSignature
    from .texte import LentilleTexte

    return {
        "texte": LentilleTexte(),
        "signature": LentilleSignature(),
        "graphe": LentilleGraphe(),
    }


LENTILLES: dict[str, Lentille] = _registry()


def obtenir_lentille(nom: str) -> Lentille:
    """Retourne une lentille par son identifiant ou lève une erreur explicite."""
    if nom not in LENTILLES:
        raise ValueError(
            f"Lentille inconnue « {nom} ». Disponibles : {', '.join(LENTILLES)}"
        )
    return LENTILLES[nom]


def cataloguer() -> list[dict[str, Any]]:
    """Métadonnées destinées à l'interface web."""
    return [
        {
            "nom": l.nom,
            "titre": l.titre,
            "description": l.description,
            "parametres": l.parametres_defaut,
        }
        for l in LENTILLES.values()
    ]


__all__ = ["Lentille", "LENTILLES", "obtenir_lentille", "cataloguer"]
