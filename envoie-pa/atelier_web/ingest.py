"""Dépôt de documents : lecture, encodages, langages et corpus de démonstration.

Ce module est le seul à accéder au disque pour le compte du moteur : les
lentilles ne reçoivent que des objets ``Document`` en mémoire.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .domaine import Document

EXTENSIONS: dict[str, str] = {
    ".py": "python",
    ".pyw": "python",
    ".java": "java",
    ".c": "c",
    ".h": "c",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascript",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
}

LIBELLES_LANGAGES: dict[str, str] = {
    "python": "Python",
    "java": "Java",
    "c": "C",
    "javascript": "JavaScript",
    "cpp": "C++",
}

_ENCODAGES = ("utf-8-sig", "utf-8", "cp1252")


class ErreurLecture(Exception):
    """Erreur explicite liée à un fichier source invalide ou illisible."""


def langage_depuis_nom(nom: str) -> str | None:
    """Déduit le langage de l'extension, sans tenir compte de la casse."""
    return EXTENSIONS.get(Path(nom).suffix.lower())


def _decoder_donnees(brut: bytes, nom: str) -> str:
    if b"\x00" in brut[:4096]:
        raise ErreurLecture(f"« {nom} » semble être un fichier binaire.")
    for encodage in _ENCODAGES:
        try:
            return brut.decode(encodage)
        except UnicodeDecodeError:
            continue
    raise ErreurLecture(
        f"« {nom} » n'a pas pu être décodé (UTF-8 ou Windows-1252 attendu)."
    )


def fabriquer_document(cle: str, nom: str, texte: str) -> Document:
    """Construit un Document en vérifiant le langage et la présence de code."""
    langage = langage_depuis_nom(nom)
    if langage is None:
        extensions = ", ".join(sorted(EXTENSIONS))
        raise ErreurLecture(
            f"Extension non prise en charge pour « {nom} » ({extensions})."
        )
    if not texte or not texte.strip():
        raise ErreurLecture(f"« {nom} » est vide ou ne contient que des espaces.")
    if "\x00" in texte[:4096]:
        raise ErreurLecture(f"« {nom} » semble être un fichier binaire.")
    return Document(
        cle=cle,
        nom=nom,
        langage=langage,
        texte=texte.replace("\r\n", "\n").replace("\r", "\n"),
        lignes=tuple(texte.replace("\r\n", "\n").replace("\r", "\n").split("\n")),
    )


@dataclass
class ResultatChargement:
    """Documents correctement lus et erreurs rencontrées, sans tout interrompre."""

    documents: list[Document]
    erreurs: list[str]


class Bibliotheque:
    """Dépôt de fichiers sources avec collecte tolérante des erreurs."""

    def __init__(self, dossier_exemples: Path | None = None) -> None:
        self.dossier_exemples = dossier_exemples or (
            Path(__file__).resolve().parent / "exemples"
        )

    def lire_fichier(self, chemin: str | Path, cle: str | None = None) -> Document:
        path = Path(chemin)
        if not path.is_file():
            raise ErreurLecture(f"Fichier introuvable : {path}")
        try:
            brut = path.read_bytes()
        except OSError as exc:
            raise ErreurLecture(f"Lecture impossible pour « {path.name} » : {exc}") from exc
        texte = _decoder_donnees(brut, path.name)
        return fabriquer_document(cle or str(path), path.name, texte)

    def charger_lot(self, chemins: Iterable[str | Path]) -> ResultatChargement:
        documents: list[Document] = []
        erreurs: list[str] = []
        for chemin in chemins:
            try:
                documents.append(self.lire_fichier(chemin))
            except ErreurLecture as exc:
                erreurs.append(str(exc))
        return ResultatChargement(documents, erreurs)

    def exemples(self) -> ResultatChargement:
        """Charge tous les fichiers du corpus de démonstration fourni."""
        if not self.dossier_exemples.is_dir():
            return ResultatChargement([], ["Dossier d'exemples introuvable."])
        chemins = sorted(
            p for p in self.dossier_exemples.rglob("*") if p.is_file()
        )
        return self.charger_lot(chemins)

    def exemple_par_nom(self, nom: str) -> Document:
        """Récupère un fichier du corpus de démonstration par son nom."""
        chemin = self.dossier_exemples / nom
        return self.lire_fichier(chemin, cle=nom)
