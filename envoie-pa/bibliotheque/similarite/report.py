"""Exports JSON, CSV et HTML des résultats de similarité."""

from __future__ import annotations

import csv
import html
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .highlight import side_by_side_html
from .languages import language_label
from .ranking import RankedResult

WARNING = (
    "Un score de similarité ne constitue pas, à lui seul, une preuve de plagiat. "
    "Toute analyse doit être complétée par une vérification humaine du contexte, "
    "des consignes et des sources."
)


def results_to_dict(
    results: Sequence[RankedResult],
    *,
    reference: str | None = None,
    level: int | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Structure JSON complète, métadonnées incluses."""
    timestamp = generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {
        "tool": "detecteur-similarite",
        "version": "0.1.0",
        "generated_at": timestamp,
        "reference": reference,
        "level": level if level is not None else (results[0].level if results else None),
        "warning": WARNING,
        "results": [result.to_dict() for result in results],
    }


def results_to_json(
    results: Sequence[RankedResult],
    *,
    reference: str | None = None,
    level: int | None = None,
    indent: int = 2,
) -> str:
    """Sérialise les résultats en JSON UTF-8 lisible."""
    payload = results_to_dict(results, reference=reference, level=level)
    return json.dumps(payload, ensure_ascii=False, indent=indent)


def results_to_csv(results: Sequence[RankedResult]) -> str:
    """Sérialise le classement en CSV (une ligne par candidat)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "rang",
            "candidat",
            "chemin",
            "langage",
            "niveau",
            "score",
            "score_pct",
            "fragments",
            "erreur",
        ]
    )
    for result in results:
        writer.writerow(
            [
                result.rank,
                result.name,
                result.path,
                language_label(result.language),
                result.level,
                f"{result.score:.6f}",
                f"{result.percent:.2f}",
                len(result.matches),
                result.error or "",
            ]
        )
    return buffer.getvalue()


def _score_class(score: float) -> str:
    if score >= 0.70:
        return "high"
    if score >= 0.40:
        return "medium"
    return "low"


def results_to_html(
    results: Sequence[RankedResult],
    *,
    reference: str | None = None,
    level: int | None = None,
    include_snippets: bool = True,
    sources: Mapping[str, str] | None = None,
    ref_text: str | None = None,
    max_snippets: int = 10,
) -> str:
    """Rapport HTML autonome.

    Si ``sources`` et ``ref_text`` sont fournis, les fragments du meilleur
    candidat (et des suivants, dans la limite de ``max_snippets``) sont affichés
    côte à côte.
    """
    rows: list[str] = []
    for result in results:
        score_class = _score_class(result.score)
        error = (
            f'<span class="error">{html.escape(result.error)}</span>'
            if result.error
            else ""
        )
        rows.append(
            "<tr>"
            f"<td>{result.rank}</td>"
            f"<td><strong>{html.escape(result.name)}</strong><br>"
            f'<span class="path">{html.escape(result.path)}</span></td>'
            f"<td>{html.escape(language_label(result.language))}</td>"
            f'<td><div class="score-cell"><span>{result.percent:.2f} %</span>'
            f'<div class="bar"><div class="fill {score_class}" '
            f'style="width:{result.percent:.2f}%"></div></div></div></td>'
            f"<td>{len(result.matches)}</td>"
            f"<td>{error}</td>"
            "</tr>"
        )

    snippet_sections: list[str] = []
    if include_snippets and ref_text is not None and sources:
        for result in list(results)[:max_snippets]:
            candidate_text = sources.get(result.path)
            if candidate_text is None:
                continue
            snippet_sections.append(
                '<section class="snippet">'
                f"<h2>{html.escape(result.name)} — {result.percent:.2f} %</h2>"
                + side_by_side_html(
                    ref_text,
                    candidate_text,
                    result.matches,
                    ref_title=reference or "Référence",
                    cand_title=result.name,
                    ref_language=language_label(
                        result.result.details.get("languages", {}).get("ref")
                    )
                    if isinstance(result.result.details.get("languages"), dict)
                    else "",
                    cand_language=language_label(result.language),
                    full_document=False,
                    warning=WARNING,
                )
                + "</section>"
            )

    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    level_text = level if level is not None else (results[0].level if results else None)
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Rapport de similarité</title>
<style>
:root {{ color-scheme: light; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; padding: 24px; background: #f5f7fa; color: #1f2933;
       font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
main {{ max-width: 1400px; margin: 0 auto; }}
h1 {{ margin: 0 0 4px; font-size: 26px; }}
h2 {{ font-size: 17px; margin: 0 0 10px; }}
.meta {{ color: #616e7c; font-size: 13px; margin-bottom: 16px; }}
.warning {{ background: #fff4e5; border: 1px solid #f0b429; color: #7a4b00;
            padding: 12px 14px; border-radius: 8px; margin-bottom: 18px; font-size: 14px; }}
.card {{ background: #fff; border: 1px solid #d9e2ec; border-radius: 10px;
         padding: 14px; margin-bottom: 18px; box-shadow: 0 1px 4px rgba(15,23,42,.06); }}
table.results {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
table.results th {{ text-align: left; padding: 8px; border-bottom: 2px solid #d9e2ec; color: #52606d; }}
table.results td {{ padding: 8px; border-bottom: 1px solid #eef2f6; vertical-align: middle; }}
.path {{ color: #7b8794; font-size: 11.5px; word-break: break-all; }}
.score-cell {{ display: flex; align-items: center; gap: 10px; min-width: 180px; }}
.score-cell > span {{ min-width: 62px; font-variant-numeric: tabular-nums; }}
.bar {{ flex: 1; height: 10px; background: #e4e7eb; border-radius: 999px; overflow: hidden; }}
.fill {{ height: 100%; border-radius: 999px; }}
.fill.high {{ background: #2f9e44; }}
.fill.medium {{ background: #f08c00; }}
.fill.low {{ background: #e03131; }}
.error {{ color: #b42318; font-size: 12px; }}
.snippet {{ margin-top: 22px; }}
.snippet h2 {{ margin: 0 0 8px; }}
footer {{ color: #7b8794; font-size: 12px; margin-top: 24px; }}
</style>
</head>
<body>
<main>
<h1>Rapport de similarité de codes sources</h1>
<div class="meta">
Référence : <strong>{html.escape(reference or "—")}</strong> ·
Niveau : <strong>{level_text if level_text is not None else "—"}</strong> ·
Généré le {generated}
</div>
<div class="warning">⚠ {html.escape(WARNING)}</div>
<div class="card">
<table class="results">
<thead><tr><th>Rang</th><th>Candidat</th><th>Langage</th><th>Score</th><th>Fragments</th><th>Erreur</th></tr></thead>
<tbody>{''.join(rows) if rows else '<tr><td colspan="6">Aucun résultat.</td></tr>'}</tbody>
</table>
</div>
{''.join(snippet_sections)}
<footer>detecteur-similarite 0.1.0 — les scores sont des indices, pas des preuves.</footer>
</main>
</body>
</html>
"""


def format_results(
    results: Sequence[RankedResult],
    fmt: str,
    *,
    reference: str | None = None,
    level: int | None = None,
) -> str:
    """Formate les résultats en ``table``, ``json`` ou ``csv``."""
    if fmt == "json":
        return results_to_json(results, reference=reference, level=level)
    if fmt == "csv":
        return results_to_csv(results)
    if fmt == "html":
        return results_to_html(results, reference=reference, level=level)
    from .ranking import format_table

    return format_table(results)


def write_report(
    results: Sequence[RankedResult],
    path: str | Path,
    *,
    reference: str | None = None,
    level: int | None = None,
    fmt: str | None = None,
    include_snippets: bool = False,
    sources: Mapping[str, str] | None = None,
    ref_text: str | None = None,
) -> Path:
    """Écrit un rapport et retourne le chemin effectif."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    chosen = (fmt or destination.suffix.lstrip(".") or "html").lower()
    if chosen == "json":
        content = results_to_json(results, reference=reference, level=level)
    elif chosen == "csv":
        content = results_to_csv(results)
    else:
        chosen = "html"
        content = results_to_html(
            results,
            reference=reference,
            level=level,
            include_snippets=include_snippets,
            sources=sources,
            ref_text=ref_text,
        )
    destination.write_text(content, encoding="utf-8")
    return destination


__all__ = [
    "WARNING",
    "format_results",
    "results_to_csv",
    "results_to_dict",
    "results_to_html",
    "results_to_json",
    "write_report",
]
