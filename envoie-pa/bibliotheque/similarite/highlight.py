"""Extraction et mise en évidence HTML des fragments similaires.

Les fragments appariés reçoivent la même couleur des deux côtés. Le rendu est
autonome (HTML + CSS) et peut être affiché dans Streamlit ou exporté.
"""

from __future__ import annotations

import html
from typing import Iterable, Sequence

from .models import Match

PALETTE: tuple[str, ...] = (
    "#ffe08a",
    "#a8e6cf",
    "#b3d9ff",
    "#ffc1e3",
    "#d7bde2",
    "#ffd8a8",
    "#c5f6fa",
    "#e6ee9c",
)

_PALETTE_BORDER: tuple[str, ...] = (
    "#d4a017",
    "#2e8b57",
    "#2b6cb0",
    "#b83280",
    "#6b46c1",
    "#c05621",
    "#00838f",
    "#7a8b1e",
)


def _line_colors(matches: Sequence[Match], side: str) -> dict[int, int]:
    """Associe à chaque ligne l'indice de couleur du premier fragment."""
    colors: dict[int, int] = {}
    for index, match in enumerate(matches):
        start = match.ref_start if side == "ref" else match.cand_start
        end = match.ref_end if side == "ref" else match.cand_end
        for line in range(max(1, start), max(start, end) + 1):
            colors.setdefault(line, index % len(PALETTE))
    return colors


def _palette_css() -> str:
    blocks = []
    for index, (background, border) in enumerate(zip(PALETTE, _PALETTE_BORDER)):
        blocks.append(
            f".hl-{index} {{ background: {background}; box-shadow: inset 4px 0 0 {border}; }}"
        )
    return "\n".join(blocks)


def _render_panel(
    text: str,
    matches: Sequence[Match],
    *,
    side: str,
    title: str,
    language: str = "",
) -> str:
    colors = _line_colors(matches, side)
    lines = text.rstrip("\n").split("\n") if text else [""]
    rows: list[str] = []
    for number, line in enumerate(lines, start=1):
        color_index = colors.get(number)
        css_class = f"hl-{color_index}" if color_index is not None else ""
        rows.append(
            "<tr>"
            f'<td class="ln">{number}</td>'
            f'<td class="line {css_class}"><code>{html.escape(line) or "&nbsp;"}</code></td>'
            "</tr>"
        )
    subtitle = f'<span class="lang">{html.escape(language)}</span>' if language else ""
    return (
        '<section class="panel">'
        f'<header><h2>{html.escape(title)}</h2>{subtitle}</header>'
        '<div class="scroll"><table class="code-table"><tbody>'
        + "".join(rows)
        + "</tbody></table></div></section>"
    )


def fragments_table_html(matches: Sequence[Match]) -> str:
    """Tableau HTML récapitulatif des fragments appariés."""
    if not matches:
        return '<p class="muted">Aucun fragment apparié au-dessus de la taille minimale.</p>'
    rows = []
    for index, match in enumerate(matches):
        color = PALETTE[index % len(PALETTE)]
        rows.append(
            "<tr>"
            f'<td><span class="swatch" style="background:{color}"></span>{index + 1}</td>'
            f"<td>{match.ref_start}–{match.ref_end}</td>"
            f"<td>{match.cand_start}–{match.cand_end}</td>"
            f"<td>{match.similarity * 100:.0f} %</td>"
            f"<td>{match.tokens}</td>"
            f"<td>{html.escape(match.label)}</td>"
            "</tr>"
        )
    return (
        '<table class="fragments"><thead><tr><th>#</th><th>Référence</th>'
        "<th>Candidat</th><th>Similarité</th><th>Tokens</th><th>Type</th></tr></thead>"
        "<tbody>" + "".join(rows) + "</tbody></table>"
    )


def side_by_side_html(
    ref_text: str,
    cand_text: str,
    matches: Sequence[Match],
    *,
    ref_title: str = "Référence",
    cand_title: str = "Candidat",
    ref_language: str = "",
    cand_language: str = "",
    full_document: bool = True,
    warning: str = "Un score de similarité ne constitue pas, à lui seul, une preuve de plagiat.",
) -> str:
    """Rend les deux sources côte à côte avec les fragments colorés."""
    body = (
        '<div class="similarity-view">'
        f'<p class="warning">⚠ {html.escape(warning)}</p>'
        '<div class="compare-grid">'
        + _render_panel(
            ref_text,
            matches,
            side="ref",
            title=ref_title,
            language=ref_language,
        )
        + _render_panel(
            cand_text,
            matches,
            side="cand",
            title=cand_title,
            language=cand_language,
        )
        + "</div>"
        '<details class="fragments-box"><summary>Fragments appariés ('
        + str(len(matches))
        + ")</summary>"
        + fragments_table_html(matches)
        + "</details></div>"
    )
    if not full_document:
        return body

    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Comparaison de code</title>
<style>
:root {{ color-scheme: light; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; padding: 16px; background: #f7f8fa; color: #1f2933;
       font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
.similarity-view {{ max-width: 1600px; margin: 0 auto; }}
.warning {{ background: #fff4e5; border: 1px solid #f0b429; color: #7a4b00;
            padding: 10px 12px; border-radius: 8px; margin: 0 0 12px; font-size: 14px; }}
.compare-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }}
@media (max-width: 1000px) {{ .compare-grid {{ grid-template-columns: 1fr; }} }}
.panel {{ background: #fff; border: 1px solid #d9e2ec; border-radius: 10px; overflow: hidden;
          box-shadow: 0 1px 4px rgba(15, 23, 42, .06); }}
.panel header {{ display: flex; justify-content: space-between; align-items: center;
                 gap: 8px; padding: 10px 12px; background: #edf2f7; border-bottom: 1px solid #d9e2ec; }}
.panel h2 {{ font-size: 14px; margin: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.lang {{ font-size: 12px; color: #52606d; background: #fff; border: 1px solid #cbd2d9;
         padding: 2px 8px; border-radius: 999px; }}
.scroll {{ max-height: 70vh; overflow: auto; }}
.code-table {{ width: 100%; border-collapse: collapse; font-family: "Cascadia Code", Consolas, monospace;
               font-size: 12.5px; line-height: 1.55; }}
.code-table .ln {{ width: 44px; min-width: 44px; text-align: right; padding: 0 8px;
                   color: #9aa5b1; background: #fbfcfd; border-right: 1px solid #eef2f6;
                   user-select: none; vertical-align: top; }}
.code-table .line {{ padding: 0 10px; white-space: pre; vertical-align: top; }}
.code-table .line code {{ font-family: inherit; }}
{_palette_css()}
.fragments-box {{ margin-top: 12px; background: #fff; border: 1px solid #d9e2ec;
                  border-radius: 10px; padding: 10px 12px; }}
.fragments-box summary {{ cursor: pointer; font-weight: 600; font-size: 14px; }}
table.fragments {{ width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 13px; }}
table.fragments th, table.fragments td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid #eef2f6; }}
.swatch {{ display: inline-block; width: 12px; height: 12px; border-radius: 3px; margin-right: 6px;
           vertical-align: -1px; border: 1px solid rgba(0,0,0,.12); }}
.muted {{ color: #7b8794; font-size: 13px; }}
</style>
</head>
<body>
{body}
</body>
</html>"""


def merge_line_ranges(matches: Iterable[Match], side: str = "ref") -> list[tuple[int, int, int]]:
    """Retourne ``(début, fin, indice_couleur)`` par fragment (débogage/UI)."""
    ranges: list[tuple[int, int, int]] = []
    for index, match in enumerate(matches):
        if side == "ref":
            ranges.append((match.ref_start, match.ref_end, index))
        else:
            ranges.append((match.cand_start, match.cand_end, index))
    return ranges


__all__ = [
    "PALETTE",
    "fragments_table_html",
    "merge_line_ranges",
    "side_by_side_html",
]
