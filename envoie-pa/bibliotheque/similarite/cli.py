"""Point d'entrée en ligne de commande.

Exemples
--------
``python -m similarite.cli --ref ref.py --cands dossier/ --level 2``
``python -m similarite.cli --ref ref.py --cands a.py b.py --level 3 --format json``
``python -m similarite.cli --ref ref.py --cands dossier/ --level 2 --html rapport.html``
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from . import __version__
from .languages import SUPPORTED_LANGUAGES
from .preprocess import read_source
from .ranking import format_table, rank
from .report import (
    WARNING,
    results_to_csv,
    results_to_html,
    results_to_json,
    write_report,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="detecteur-similarite",
        description=(
            "Compare un code source de référence à des candidats et classe les "
            "scores de similarité (0–100 %)."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Niveaux : 1 = texte, 2 = tokens normalisés, 3 = structure "
            "multi-langages.\n\n" + WARNING
        ),
    )
    parser.add_argument("--ref", required=True, type=Path, help="Fichier de référence")
    parser.add_argument(
        "--cands",
        required=True,
        nargs="+",
        type=Path,
        help="Fichiers et/ou dossiers candidats (les dossiers sont parcourus)",
    )
    parser.add_argument("--level", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--format", choices=("table", "json", "csv", "html"), default="table")
    parser.add_argument("--output", type=Path, help="Écrit la sortie dans un fichier")
    parser.add_argument("--html", type=Path, help="Génère un rapport HTML détaillé")
    parser.add_argument("--top", type=int, default=None, help="Limite aux N meilleurs")
    parser.add_argument("--k", type=int, default=5, help="Taille des k-grammes (niveau 2/3)")
    parser.add_argument("--window", type=int, default=4, help="Fenêtre Winnowing")
    parser.add_argument(
        "--min-tile", type=int, default=None, help="Longueur minimale des tuiles GST"
    )
    parser.add_argument("--ngram", type=int, default=3, help="Taille des n-grammes (niveau 1)")
    parser.add_argument(
        "--lang",
        choices=SUPPORTED_LANGUAGES,
        default=None,
        help="Force le langage des deux fichiers",
    )
    parser.add_argument(
        "--ref-lang",
        choices=SUPPORTED_LANGUAGES,
        default=None,
        help="Force le langage de la référence",
    )
    parser.add_argument(
        "--cand-lang",
        choices=SUPPORTED_LANGUAGES,
        default=None,
        help="Force le langage des candidats",
    )
    parser.add_argument(
        "--ignore-comments",
        action="store_true",
        help="Ignore les commentaires au niveau 1",
    )
    parser.add_argument(
        "--no-functions",
        action="store_true",
        help="Désactive l'appariement des fonctions (niveau 2)",
    )
    parser.add_argument(
        "--same-lang-weight",
        type=float,
        default=None,
        help="Poids du niveau 2 dans le niveau 3 pour un même langage (0–1)",
    )
    parser.add_argument(
        "--weights",
        default=None,
        help=(
            "Poids JSON, ex. '{\"gst\":0.6,\"winnowing\":0.3,\"functions\":0.1}' "
            "ou '{\"sequence\":0.4,\"profile\":0.2,\"functions\":0.2,\"merkle\":0.2}'"
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _parse_weights(raw: str | None) -> dict[str, float] | None:
    if raw is None:
        return None
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"--weights doit être un JSON valide : {exc}") from exc
    if not isinstance(payload, dict) or not all(
        isinstance(key, str) and isinstance(value, (int, float))
        for key, value in payload.items()
    ):
        raise ValueError("--weights doit être un objet JSON de nombres")
    return {str(key): float(value) for key, value in payload.items()}


def _build_options(args: argparse.Namespace) -> dict[str, Any]:
    weights = _parse_weights(args.weights)
    if args.level == 1:
        if args.ngram <= 0:
            raise ValueError("--ngram doit être strictement positif")
        options: dict[str, Any] = {
            "ngram_size": args.ngram,
            "ignore_comments": args.ignore_comments,
        }
    else:
        if args.k <= 0:
            raise ValueError("--k doit être strictement positif")
        if args.window <= 0:
            raise ValueError("--window doit être strictement positif")
        if args.min_tile is not None and args.min_tile <= 0:
            raise ValueError("--min-tile doit être strictement positif")
        if args.level == 2:
            options = {
                "k": args.k,
                "window": args.window,
                "min_tile": args.min_tile,
                "use_functions": not args.no_functions,
            }
        else:
            options = {
                "k": args.k,
                "window": args.window,
                "min_tile": args.min_tile,
            }
            if args.same_lang_weight is not None:
                if not 0.0 <= args.same_lang_weight <= 1.0:
                    raise ValueError("--same-lang-weight doit être compris entre 0 et 1")
                options["same_language_weight"] = args.same_lang_weight
    if weights is not None:
        options["weights"] = weights
    return options


def main(argv: Sequence[str] | None = None) -> int:
    """Exécute la CLI et retourne un code de sortie."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:
            pass

    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        options = _build_options(args)
        if args.top is not None and args.top <= 0:
            raise ValueError("--top doit être strictement positif")
        results = rank(
            args.ref,
            args.cands,
            level=args.level,
            reference_language=args.ref_lang or args.lang,
            candidate_language=args.cand_lang or args.lang,
            **options,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # pragma: no cover - garde-fou CLI
        print(f"Erreur inattendue : {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    shown = results[: args.top] if args.top else results
    reference_name = str(args.ref)

    if args.format == "json":
        content = results_to_json(shown, reference=reference_name, level=args.level)
    elif args.format == "csv":
        content = results_to_csv(shown)
    elif args.format == "html":
        content = results_to_html(
            shown, reference=reference_name, level=args.level
        )
    else:
        header = (
            f"Référence : {reference_name}\n"
            f"Niveau : {args.level}\n"
            f"Candidats comparés : {len(results)}\n"
        )
        content = header + "\n" + format_table(shown)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content, encoding="utf-8")
        print(f"Résultats écrits dans {args.output}")
    else:
        print(content)

    if args.html:
        try:
            ref_text = read_source(args.ref)
            sources = {item.path: read_source(item.path) for item in shown}
            write_report(
                shown,
                args.html,
                reference=reference_name,
                level=args.level,
                fmt="html",
                include_snippets=True,
                sources=sources,
                ref_text=ref_text,
            )
            print(f"Rapport HTML écrit dans {args.html}")
        except Exception as exc:  # pragma: no cover
            print(f"Impossible d'écrire le rapport HTML : {exc}", file=sys.stderr)
            return 1

    if args.format != "table":
        print(WARNING, file=sys.stderr)
    else:
        print("\n" + WARNING)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
