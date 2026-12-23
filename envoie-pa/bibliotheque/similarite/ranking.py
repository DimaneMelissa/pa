"""Classement de plusieurs candidats par rapport à une référence."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .languages import detect_language, is_supported_source, language_label
from .models import Result
from .preprocess import read_source


def _compare_texts(*args: Any, **kwargs: Any) -> Result:
    """Import paresseux pour éviter un cycle ``__init__`` ↔ ``ranking``."""
    from . import compare

    return compare(*args, **kwargs)


@dataclass
class RankedResult:
    """Un candidat classé, avec son résultat de comparaison complet."""

    path: str
    name: str
    language: str | None
    level: int
    result: Result
    rank: int = 0
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def score(self) -> float:
        return self.result.score

    @property
    def percent(self) -> float:
        return self.result.percent

    @property
    def matches(self):
        return self.result.matches

    def to_dict(self) -> dict[str, Any]:
        return {
            "rank": self.rank,
            "name": self.name,
            "path": self.path,
            "language": self.language,
            "language_label": language_label(self.language),
            "level": self.level,
            "score": round(self.result.score, 6),
            "percent": self.result.percent,
            "error": self.error,
            "matches": [m.to_dict() for m in self.result.matches],
            "details": self.result.details,
            **({"metadata": self.metadata} if self.metadata else {}),
        }


def _expand_candidates(paths: str | Path | Iterable[str | Path]) -> list[Path]:
    if isinstance(paths, (str, Path)):
        raw: list[str | Path] = [paths]
    else:
        raw = list(paths)

    expanded: list[Path] = []
    for item in raw:
        path = Path(item)
        if path.is_dir():
            expanded.extend(
                sorted(
                    candidate
                    for candidate in path.rglob("*")
                    if candidate.is_file() and is_supported_source(candidate)
                )
            )
        elif path.is_file():
            expanded.append(path)
        else:
            raise FileNotFoundError(f"Fichier ou dossier introuvable : {path}")
    return expanded


def _same_file(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return str(a) == str(b)


def rank(
    reference_path: str | Path,
    candidate_paths: str | Path | Iterable[str | Path],
    level: int = 1,
    *,
    reference_language: str | None = None,
    candidate_language: str | None = None,
    include_errors: bool = True,
    **options: Any,
) -> list[RankedResult]:
    """Compare une référence à des candidats et trie par score décroissant.

    Parameters
    ----------
    reference_path:
        Fichier de référence.
    candidate_paths:
        Fichier, dossier (parcouru récursivement) ou liste de fichiers.
    level:
        Niveau 1, 2 ou 3.
    reference_language / candidate_language:
        Forcent la langue (sinon détection par extension).
    include_errors:
        Conserve les candidats illisibles avec un score nul et ``error``.
    **options:
        Options transmises au niveau de comparaison (``k``, ``weights``...).

    Returns
    -------
    list[RankedResult]
        Candidats triés du plus similaire au moins similaire. En cas d'égalité,
        le nom de fichier départage.
    """
    if level not in (1, 2, 3):
        raise ValueError("level doit valoir 1, 2 ou 3")

    ref_path = Path(reference_path)
    if not ref_path.is_file():
        raise FileNotFoundError(f"Référence introuvable : {ref_path}")

    ref_text = read_source(ref_path)
    ref_language = reference_language or detect_language(ref_path, ref_text)

    results: list[RankedResult] = []
    for cand_path in _expand_candidates(candidate_paths):
        if _same_file(ref_path, cand_path):
            continue
        try:
            cand_text = read_source(cand_path)
            cand_language = candidate_language or detect_language(cand_path, cand_text)
            # ``lang`` reste accepté pour compatibilité avec l'interface commune.
            pair_options = dict(options)
            pair_options.pop("lang", None)
            result = _compare_texts(
                ref_text,
                cand_text,
                level=level,
                language=ref_language if ref_language == cand_language else None,
                language_ref=ref_language,
                language_cand=cand_language,
                **pair_options,
            )
            results.append(
                RankedResult(
                    path=str(cand_path),
                    name=cand_path.name,
                    language=cand_language,
                    level=level,
                    result=result,
                )
            )
        except Exception as exc:  # un candidat cassé ne doit pas arrêter le lot
            if not include_errors:
                raise
            results.append(
                RankedResult(
                    path=str(cand_path),
                    name=cand_path.name,
                    language=None,
                    level=level,
                    result=Result(score=0.0),
                    error=f"{type(exc).__name__}: {exc}",
                )
            )

    results.sort(key=lambda item: (-item.score, item.name.lower(), item.path.lower()))
    for index, item in enumerate(results, start=1):
        item.rank = index
    return results


def rank_texts(
    reference_text: str,
    candidates: Mapping[str, str] | Sequence[tuple[str, str]],
    level: int = 1,
    *,
    reference_language: str | None = None,
    candidate_language: str | None = None,
    **options: Any,
) -> list[RankedResult]:
    """Variante de :func:`rank` travaillant sur des textes (Streamlit, tests).

    ``candidates`` est soit un dictionnaire ``{nom: texte}``, soit une
    séquence de couples ``(nom, texte)``.
    """
    if level not in (1, 2, 3):
        raise ValueError("level doit valoir 1, 2 ou 3")
    items: list[tuple[str, str]]
    if isinstance(candidates, Mapping):
        items = list(candidates.items())
    else:
        items = list(candidates)

    results: list[RankedResult] = []
    for name, text in items:
        language = candidate_language or detect_language(name, text)
        ref_lang = reference_language
        try:
            result = _compare_texts(
                reference_text,
                text,
                level=level,
                language=ref_lang if ref_lang == language else None,
                language_ref=ref_lang,
                language_cand=language,
                **options,
            )
            results.append(
                RankedResult(
                    path=name,
                    name=name,
                    language=language,
                    level=level,
                    result=result,
                )
            )
        except Exception as exc:
            results.append(
                RankedResult(
                    path=name,
                    name=name,
                    language=language,
                    level=level,
                    result=Result(score=0.0),
                    error=f"{type(exc).__name__}: {exc}",
                )
            )
    results.sort(key=lambda item: (-item.score, item.name.lower(), item.path.lower()))
    for index, item in enumerate(results, start=1):
        item.rank = index
    return results


def format_table(results: Sequence[RankedResult], *, limit: int | None = None) -> str:
    """Tableau texte lisible pour la CLI."""
    shown = list(results[:limit]) if limit else list(results)
    if not shown:
        return "Aucun candidat à afficher."
    rows = [("Rang", "Candidat", "Langage", "Score", "Fragments")]
    for item in shown:
        rows.append(
            (
                str(item.rank),
                item.name,
                language_label(item.language),
                f"{item.percent:.2f} %",
                str(len(item.matches)),
            )
        )
    widths = [max(len(str(row[i])) for row in rows) for i in range(len(rows[0]))]
    lines = []
    for row_index, row in enumerate(rows):
        lines.append(
            "  ".join(str(value).ljust(widths[i]) for i, value in enumerate(row))
        )
        if row_index == 0:
            lines.append("  ".join("-" * width for width in widths))
    return "\n".join(lines)


__all__ = ["RankedResult", "format_table", "rank", "rank_texts"]
