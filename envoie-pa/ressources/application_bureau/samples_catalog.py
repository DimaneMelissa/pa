"""Découverte des jeux d'échantillons, y compris dans l'exécutable gelé."""

from __future__ import annotations

import sys
from pathlib import Path

SCENARIOS: dict[str, str] = {
    "identical": "Copies identiques",
    "modified": "Versions modifiées",
    "unrelated": "Algorithmes sans relation",
    "cross_language": "Même algorithme, langages différents",
}

SCENARIO_LABELS: list[str] = list(SCENARIOS.values())
LABEL_TO_SCENARIO: dict[str, str] = {label: key for key, label in SCENARIOS.items()}

_DEFAULT_REFERENCES: dict[str, str] = {
    "identical": "bubble_sort_ref.py",
    "modified": "bubble_sort_ref.py",
    "unrelated": "bubble_sort_ref.py",
    "cross_language": "bubble_sort/bubble_sort.py",
}


def project_root() -> Path:
    """Racine du projet, ou dossier d'extraction de l'exécutable PyInstaller."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parents[1]


def samples_dir() -> Path:
    return project_root() / "jeux_essai"


def docs_dir() -> Path:
    return project_root() / "documentation"


def list_sample_files(scenario: str) -> list[Path]:
    """Fichiers sources pris en charge pour un scénario, triés."""
    from similarite.languages import is_supported_source

    base = samples_dir() / scenario
    if not base.is_dir():
        return []
    return sorted(
        path
        for path in base.rglob("*")
        if path.is_file() and is_supported_source(path)
    )


def sample_labels(scenario: str) -> dict[str, Path]:
    """Libellés courts (relatifs au scénario) vers chemins absolus."""
    base = samples_dir() / scenario
    labels: dict[str, Path] = {}
    for path in list_sample_files(scenario):
        try:
            labels[path.relative_to(base).as_posix()] = path
        except ValueError:
            labels[path.name] = path
    return labels


def default_reference(scenario: str, labels: list[str]) -> str:
    """Référence proposée par défaut pour un scénario."""
    preferred = _DEFAULT_REFERENCES.get(scenario)
    if preferred and preferred in labels:
        return preferred
    return labels[0] if labels else ""


def default_candidates(scenario: str, labels: list[str], reference: str) -> list[str]:
    """Candidats proposés par défaut (tous sauf la référence)."""
    if scenario == "cross_language" and reference:
        folder = str(Path(reference).parent)
        same_folder = [
            label
            for label in labels
            if str(Path(label).parent) == folder and label != reference
        ]
        if same_folder:
            return same_folder
    return [label for label in labels if label != reference]
