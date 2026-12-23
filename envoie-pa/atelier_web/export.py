"""Sérialisation d'un rapport en JSON, CSV ou HTML autonome."""

from __future__ import annotations

import csv
import html
import io
import json

from .domaine import Rapport


def en_json(rapport: Rapport) -> str:
    """JSON indenté, lisible par l'interface et par d'autres outils."""
    return json.dumps(rapport.vers_dict(), ensure_ascii=False, indent=2)


def en_csv(rapport: Rapport) -> str:
    """CSV avec séparateur « ; » et BOM UTF-8 pour Excel francophone."""
    tampon = io.StringIO()
    colonnes = [
        "rang",
        "candidat",
        "langage",
        "score_pct",
        "sous_scores",
        "zones",
        "explication",
        "erreur",
        "avertissement_ethique",
    ]
    ecrivain = csv.DictWriter(tampon, fieldnames=colonnes, delimiter=";")
    ecrivain.writeheader()
    for d in rapport.diagnostics:
        ecrivain.writerow(
            {
                "rang": d.rang,
                "candidat": d.nom,
                "langage": d.langage,
                "score_pct": f"{d.pourcentage:.2f}",
                "sous_scores": "; ".join(
                    f"{k}={v * 100:.1f}%" for k, v in d.sous_scores.items()
                ),
                "zones": len(d.blocs),
                "explication": d.explication,
                "erreur": d.erreur or "",
                "avertissement_ethique": rapport.avertissement,
            }
        )
    return "\ufeff" + tampon.getvalue()


def en_html(rapport: Rapport) -> str:
    """Rapport HTML autonome : tableau, sous-scores, zones et mise en garde."""
    e = html.escape
    lignes: list[str] = [
        "<!doctype html>",
        '<html lang="fr"><head><meta charset="utf-8">',
        "<title>Sillage — rapport de similarité</title>",
        "<style>",
        "body{font:15px/1.5 system-ui,sans-serif;color:#20302b;background:#f7f4ee;"
        "max-width:1080px;margin:2rem auto;padding:0 1.5rem}",
        "h1{font-family:Georgia,serif;color:#0f766e}",
        ".garde{border-left:5px solid #c2593f;background:#fff3e6;padding:1rem;"
        "margin:1.5rem 0}",
        "table{border-collapse:collapse;width:100%;background:#fff;margin:1rem 0}",
        "th,td{border:1px solid #ddd6c7;padding:.55rem;text-align:left}",
        "th{background:#eae3d5}",
        ".carte{background:#fff;border:1px solid #ddd6c7;padding:1rem;margin:1rem 0}",
        ".barre{height:9px;background:#e6e0d3;border-radius:5px;overflow:hidden}",
        ".barre>span{display:block;height:100%;background:#0f766e}",
        "code{background:#eee8dc;padding:.1rem .3rem}",
        "</style></head><body>",
        "<h1>Atelier web · rapport d'empreintes de code</h1>",
        f"<p>Lentille : <strong>{e(rapport.lentille)}</strong> · Référence : "
        f"<code>{e(rapport.reference)}</code> · Généré le {e(rapport.genere_le)}</p>",
        f'<div class="garde"><strong>Mise en garde éthique :</strong> '
        f"{e(rapport.avertissement)}</div>",
        "<table><thead><tr><th>Rang</th><th>Candidat</th><th>Langage</th>"
        "<th>Score</th><th>Zones</th><th>État</th></tr></thead><tbody>",
    ]
    for d in rapport.diagnostics:
        etat = e(d.erreur) if d.erreur else "analysé"
        lignes.append(
            f"<tr><td>{d.rang or '—'}</td><td>{e(d.nom)}</td>"
            f"<td>{e(d.langage)}</td><td>{d.pourcentage:.2f} %</td>"
            f"<td>{len(d.blocs)}</td><td>{etat}</td></tr>"
        )
    lignes.append("</tbody></table>")

    for d in rapport.diagnostics:
        lignes.append(f'<div class="carte"><h2>{d.rang or "—"}. {e(d.nom)}</h2>')
        lignes.append(
            f'<div class="barre"><span style="width:{d.pourcentage:.1f}%"></span></div>'
        )
        lignes.append(f"<p>{e(d.explication)}</p>")
        if d.sous_scores:
            lignes.append("<ul>")
            for cle, valeur in d.sous_scores.items():
                lignes.append(
                    f"<li>{e(cle)} : <strong>{valeur * 100:.1f} %</strong></li>"
                )
            lignes.append("</ul>")
        if d.blocs:
            lignes.append("<table><thead><tr><th>Référence (lignes)</th>"
                          "<th>Candidat (lignes)</th><th>Intensité</th>"
                          "<th>Origine</th></tr></thead><tbody>")
            for b in d.blocs:
                lignes.append(
                    f"<tr><td>{b.debut_ref}–{b.fin_ref}</td>"
                    f"<td>{b.debut_cand}–{b.fin_cand}</td>"
                    f"<td>{b.intensite * 100:.0f} %</td>"
                    f"<td>{e(b.origine)}</td></tr>"
                )
            lignes.append("</tbody></table>")
        lignes.append("</div>")

    lignes.append("</body></html>")
    return "\n".join(lignes)


def exporter(rapport: Rapport, format_sortie: str) -> tuple[str, str]:
    """Renvoie (contenu, extension) pour le format demandé."""
    format_sortie = format_sortie.lower()
    if format_sortie == "json":
        return en_json(rapport), ".json"
    if format_sortie == "csv":
        return en_csv(rapport), ".csv"
    if format_sortie == "html":
        return en_html(rapport), ".html"
    raise ValueError(f"Format inconnu : {format_sortie} (json, csv ou html)")
