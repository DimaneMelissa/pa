"""Objets de valeurs échangés entre le dépôt, les lentilles et l'interface.

Aucune de ces structures ne dépend de Tkinter ni d'un format de rapport :
elles constituent le contrat interne du pipeline.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from . import AVERTISSEMENT, __version__


@dataclass(frozen=True)
class Document:
    """Un fichier source chargé, avec son langage et ses lignes d'origine."""

    cle: str
    nom: str
    langage: str
    texte: str
    lignes: tuple[str, ...]

    @property
    def nombre_de_lignes(self) -> int:  # pragma: no cover - propriété descriptive
        return len(self.lignes)

    def vers_dict(self) -> dict[str, Any]:
        return {
            "cle": self.cle,
            "nom": self.nom,
            "langage": self.langage,
            "texte": self.texte,
        }


@dataclass(frozen=True)
class BlocCommun:
    """Une zone de ressemblance, exprimée en lignes 1-based inclusives."""

    debut_ref: int
    fin_ref: int
    debut_cand: int
    fin_cand: int
    intensite: float
    origine: str

    def vers_dict(self) -> dict[str, Any]:
        return {
            "debut_ref": self.debut_ref,
            "fin_ref": self.fin_ref,
            "debut_cand": self.debut_cand,
            "fin_cand": self.fin_cand,
            "intensite": round(self.intensite, 4),
            "origine": self.origine,
        }


@dataclass
class Diagnostic:
    """Résultat de la comparaison d'un candidat contre la référence."""

    cle: str
    nom: str
    langage: str
    score: float
    sous_scores: dict[str, float] = field(default_factory=dict)
    explication: str = ""
    blocs: list[BlocCommun] = field(default_factory=list)
    carte: list[list[float]] = field(default_factory=list)
    erreur: str | None = None
    rang: int = 0

    @property
    def pourcentage(self) -> float:
        return round(self.score * 100.0, 2)

    def vers_dict(self) -> dict[str, Any]:
        return {
            "rang": self.rang,
            "cle": self.cle,
            "nom": self.nom,
            "langage": self.langage,
            "score": round(self.score, 6),
            "pourcentage": self.pourcentage,
            "sous_scores": {
                k: round(v, 4) for k, v in self.sous_scores.items()
            },
            "explication": self.explication,
            "blocs": [b.vers_dict() for b in self.blocs],
            "carte": [
                [round(valeur, 3) for valeur in ligne] for ligne in self.carte
            ],
            "erreur": self.erreur,
        }


@dataclass
class Rapport:
    """Résultat complet d'une campagne de comparaison."""

    lentille: str
    reference: str
    parametres: dict[str, Any]
    diagnostics: list[Diagnostic]
    genere_le: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        )
    )
    version: str = __version__
    avertissement: str = AVERTISSEMENT

    def vers_dict(self) -> dict[str, Any]:
        return {
            "outil": "atelier_web",
            "version": self.version,
            "genere_le": self.genere_le,
            "lentille": self.lentille,
            "reference": self.reference,
            "parametres": self.parametres,
            "avertissement": self.avertissement,
            "diagnostics": [d.vers_dict() for d in self.diagnostics],
        }

    @classmethod
    def depuis_dict(cls, donnees: dict[str, Any]) -> Rapport:
        """Reconstruit un rapport à partir de la sérialisation JSON."""
        diagnostics: list[Diagnostic] = []
        for brut in donnees.get("diagnostics", []):
            blocs = [
                BlocCommun(
                    debut_ref=int(b["debut_ref"]),
                    fin_ref=int(b["fin_ref"]),
                    debut_cand=int(b["debut_cand"]),
                    fin_cand=int(b["fin_cand"]),
                    intensite=float(b.get("intensite", 0.0)),
                    origine=str(b.get("origine", "")),
                )
                for b in brut.get("blocs", [])
            ]
            diagnostics.append(
                Diagnostic(
                    cle=str(brut.get("cle", "")),
                    nom=str(brut.get("nom", "")),
                    langage=str(brut.get("langage", "")),
                    score=float(brut.get("score", 0.0)),
                    sous_scores={
                        str(k): float(v)
                        for k, v in brut.get("sous_scores", {}).items()
                    },
                    explication=str(brut.get("explication", "")),
                    blocs=blocs,
                    carte=[
                        [float(v) for v in ligne]
                        for ligne in brut.get("carte", [])
                    ],
                    erreur=brut.get("erreur"),
                    rang=int(brut.get("rang", 0)),
                )
            )
        return cls(
            lentille=str(donnees.get("lentille", "texte")),
            reference=str(donnees.get("reference", "")),
            parametres=dict(donnees.get("parametres", {})),
            diagnostics=diagnostics,
            genere_le=str(
                donnees.get("genere_le", datetime.now(timezone.utc).isoformat())
            ),
            version=str(donnees.get("version", __version__)),
            avertissement=str(donnees.get("avertissement", AVERTISSEMENT)),
        )


def score_borne(valeur: float) -> float:
    """Ramène un score réel dans l'intervalle [0, 1]."""
    return max(0.0, min(1.0, float(valeur)))


def vers_json_serialisable(objet: Any) -> Any:
    """Convertit récursivement un objet de domaine en structures JSON."""
    if hasattr(objet, "vers_dict"):
        return objet.vers_dict()
    if isinstance(objet, dict):
        return {k: vers_json_serialisable(v) for k, v in objet.items()}
    if isinstance(objet, (list, tuple)):
        return [vers_json_serialisable(v) for v in objet]
    return asdict(objet) if hasattr(objet, "__dataclass_fields__") else objet
