"""Service d'orchestration : charge les documents, applique une lentille, classe.

Le moteur ne connaît ni l'interface ni les fichiers de sortie : il reçoit des
``Document`` et renvoie un ``Rapport`` sérialisable.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from .domaine import Diagnostic, Document, Rapport
from .ingest import Bibliotheque, ErreurLecture
from .lentilles import obtenir_lentille


class MoteurAnalyse:
    """Orchestre une campagne de comparaison avec une lentille donnée."""

    def __init__(self, bibliotheque: Bibliotheque | None = None) -> None:
        self.bibliotheque = bibliotheque or Bibliotheque()

    def analyser(
        self,
        reference: Document,
        candidats: Sequence[Document],
        lentille: str,
        parametres: dict[str, object] | None = None,
    ) -> Rapport:
        strategie = obtenir_lentille(lentille)
        options = {**strategie.parametres_defaut, **(parametres or {})}
        diagnostics: list[Diagnostic] = []

        for candidat in candidats:
            try:
                diagnostic = strategie.analyser(reference, candidat, options)
            except Exception as exc:  # un candidat défaillant ne bloque pas le lot
                diagnostic = Diagnostic(
                    cle=candidat.cle,
                    nom=candidat.nom,
                    langage=candidat.langage,
                    score=0.0,
                    explication="Comparaison impossible pour ce candidat.",
                    erreur=f"{type(exc).__name__} : {exc}",
                )
            diagnostics.append(diagnostic)

        diagnostics.sort(key=lambda d: (d.erreur is not None, -d.score, d.nom))
        for rang, diagnostic in enumerate(
            [d for d in diagnostics if d.erreur is None], start=1
        ):
            diagnostic.rang = rang

        return Rapport(
            lentille=strategie.nom,
            reference=reference.nom,
            parametres=options,
            diagnostics=diagnostics,
        )

    def analyser_fichiers(
        self,
        reference_path: str | Path,
        chemins_candidats: Sequence[str | Path],
        lentille: str,
        parametres: dict[str, object] | None = None,
    ) -> tuple[Rapport | None, list[str]]:
        """Variante de commodité pour la ligne de commande."""
        try:
            reference = self.bibliotheque.lire_fichier(reference_path)
        except ErreurLecture as exc:
            return None, [str(exc)]
        chargement = self.bibliotheque.charger_lot(chemins_candidats)
        if not chargement.documents:
            return None, chargement.erreurs or ["Aucun candidat lisible."]
        rapport = self.analyser(
            reference, chargement.documents, lentille, parametres
        )
        return rapport, chargement.erreurs
