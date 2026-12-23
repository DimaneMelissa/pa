"""Sillage — détecteur d'empreintes de similarité entre codes sources.

Projet indépendant reposant sur un pipeline à stratégies remplaçables
(« lentilles ») et sur une interface web locale en quatre étapes.

Trois lentilles sont disponibles :
- ``texte``     : TF-IDF + cosinus sur shingles de caractères ;
- ``signature`` : MinHash + LSH et recherche de segments par Rabin-Karp ;
- ``graphe``    : graphe de flot de contrôle + noyau 1-WL et métriques logicielles.
"""

from __future__ import annotations

__version__ = "2.0.0"

AVERTISSEMENT = (
    "Un score élevé ne prouve pas un plagiat : il signale une ressemblance à "
    "vérifier par une personne, au regard des consignes, du contexte et des "
    "sources de chaque travail."
)

__all__ = ["__version__", "AVERTISSEMENT"]
