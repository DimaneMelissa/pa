Interface en ligne de commande de l'atelier web : `python -m atelier_web ...`.

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import AVERTISSEMENT, __version__
from .export import exporter
from .ingest import Bibliotheque
from .lentilles import cataloguer
from .moteur import MoteurAnalyse
from .serveur import demarrer

_LENTILLES = [l["nom"] for l in cataloguer()]


def _construire_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="atelier_web",
        description="Détection d'empreintes de similarité entre codes sources.",
        epilog=AVERTISSEMENT,
    )
    parser.add_argument("--version", action="version", version=f"Atelier web {__version__}")
    sous = parser.add_subparsers(dest="commande")

    web = sous.add_parser("web", help="Lance l'assistant web local en 4 étapes")
    web.add_argument("--port", type=int, default=8765)
    web.add_argument("--ouvrir", action="store_true", help="Ouvre le navigateur")

    ana = sous.add_parser("analyser", help="Compare un fichier à un lot de candidats")
    ana.add_argument("--ref", required=True, help="Fichier de référence")
    ana.add_argument(
        "--cands", nargs="+", required=True, help="Fichiers ou dossiers candidats"
    )
    ana.add_argument("--lentille", choices=_LENTILLES, default="texte")
    ana.add_argument("--shingle", type=int, default=None)
    ana.add_argument("--fenetre", type=int, default=None)
    ana.add_argument("--permutations", type=int, default=None)
    ana.add_argument("--segment", type=int, default=None)
    ana.add_argument("--tours", type=int, default=None)
    ana.add_argument(
        "--format", choices=["table", "json", "csv", "html"], default="table"
    )
    ana.add_argument("--sortie", default=None, help="Écrit le rapport dans un fichier")

    sous.add_parser("exemples", help="Affiche le corpus de démonstration")
    return parser


def _developper_candidats(chemins: list[str]) -> list[Path]:
    resultat: list[Path] = []
    for brut in chemins:
        chemin = Path(brut)
        if chemin.is_dir():
            resultat.extend(
                sorted(p for p in chemin.rglob("*") if p.is_file())
            )
        else:
            resultat.append(chemin)
    return resultat


def _table(rapport: object) -> str:
    lignes = [
        f"Lentille : {rapport.lentille} | Référence : {rapport.reference}",
        "-" * 78,
        f"{'Rang':<5}{'Candidat':<30}{'Langage':<12}{'Score':>10}  État",
        "-" * 78,
    ]
    for d in rapport.diagnostics:
        etat = d.erreur or "ok"
        lignes.append(
            f"{d.rang or '-':<5}{d.nom[:29]:<30}{d.langage:<12}"
            f"{d.pourcentage:>9.2f} %  {etat}"
        )
    lignes.append("-" * 78)
    lignes.append(f"⚠ {rapport.avertissement}")
    return "\n".join(lignes)


def main(argv: list[str] | None = None) -> int:
    args = _construire_parser().parse_args(argv)
    commande = args.commande or "web"

    if commande == "web":
        demarrer(port=args.port, ouvrir=args.ouvrir)
        return 0

    bibliotheque = Bibliotheque()
    if commande == "exemples":
        chargement = bibliotheque.exemples()
        for doc in chargement.documents:
            print(f"{doc.nom:<28} {doc.langage:<12} {len(doc.lignes):>4} lignes")
        for erreur in chargement.erreurs:
            print(f"ERREUR : {erreur}", file=sys.stderr)
        return 0 if chargement.documents else 1

    options = {
        cle: getattr(args, cle)
        for cle in ("shingle", "fenetre", "permutations", "segment", "tours")
        if getattr(args, cle) is not None
    }
    rapport, erreurs = MoteurAnalyse(bibliotheque).analyser_fichiers(
        args.ref, _developper_candidats(args.cands), args.lentille, options
    )
    for message in erreurs:
        print(f"AVERTISSEMENT de chargement : {message}", file=sys.stderr)
    if rapport is None:
        print("Aucune analyse possible.", file=sys.stderr)
        return 2

    if args.sortie:
        contenu, _extension = exporter(rapport, args.format)
        cible = Path(args.sortie)
        cible.parent.mkdir(parents=True, exist_ok=True)
        cible.write_text(contenu, encoding="utf-8")
        print(f"Rapport écrit : {cible}")
    elif args.format == "table":
        print(_table(rapport))
    else:
        contenu, _extension = exporter(rapport, args.format)
        print(contenu)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
