"""Serveur web local de l'assistant Sillage (bibliothèque standard uniquement).

Application mono-poste : écoute sur 127.0.0.1, aucune connexion sortante,
aucun framework web à installer. Les fichiers sont transmis en JSON par le
navigateur (FileReader), ce qui évite toute dépendance au routage multipart.
"""

from __future__ import annotations

import json
import mimetypes
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from . import __version__
from .domaine import Diagnostic, Rapport
from .export import exporter
from .ingest import Bibliotheque, ErreurLecture, fabriquer_document
from .lentilles import cataloguer
from .moteur import MoteurAnalyse

UI_DIR = Path(__file__).resolve().parent / "interface"
TAILLE_MAX = 8 * 1024 * 1024

_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
}


class _FichierSillage(BaseHTTPRequestHandler):
    """Gestionnaire HTTP pour l'interface et l'API JSON."""

    server_version = f"Sillage/{__version__}"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Journal réduit : une ligne par requête, sans bruit de navigateur.
        print(f"[atelier_web] {self.address_string()} {format % args}")

    def _envoyer_json(self, donnees: Any, statut: int = 200) -> None:
        corps = json.dumps(donnees, ensure_ascii=False).encode("utf-8")
        self.send_response(statut)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corps)

    def _envoyer_fichier(self, chemin: Path) -> None:
        if not chemin.is_file():
            self._envoyer_json({"erreur": "Ressource introuvable."}, 404)
            return
        donnees = chemin.read_bytes()
        self.send_response(200)
        self.send_header(
            "Content-Type",
            _TYPES.get(chemin.suffix.lower())
            or mimetypes.guess_type(chemin.name)[0]
            or "application/octet-stream",
        )
        self.send_header("Content-Length", str(len(donnees)))
        self.end_headers()
        self.wfile.write(donnees)

    def _corps_json(self) -> dict[str, Any]:
        taille = int(self.headers.get("Content-Length", "0"))
        if taille <= 0 or taille > TAILLE_MAX:
            raise ValueError("Requête vide ou trop volumineuse (8 Mo maximum).")
        return json.loads(self.rfile.read(taille).decode("utf-8"))

    def do_GET(self) -> None:  # noqa: N802
        chemin = urlparse(self.path).path
        if chemin in ("/", "/index.html"):
            self._envoyer_fichier(UI_DIR / "index.html")
        elif chemin.startswith("/static/"):
            nom = chemin[len("/static/") :]
            cible = (UI_DIR / nom).resolve()
            if UI_DIR.resolve() not in cible.parents:
                self._envoyer_json({"erreur": "Chemin interdit."}, 403)
                return
            self._envoyer_fichier(cible)
        elif chemin == "/api/lentilles":
            self._envoyer_json({"lentilles": cataloguer()})
        elif chemin == "/api/exemples":
            chargement = Bibliotheque().exemples()
            self._envoyer_json(
                {
                    "documents": [d.vers_dict() for d in chargement.documents],
                    "erreurs": chargement.erreurs,
                }
            )
        else:
            self._envoyer_json({"erreur": "Route inconnue."}, 404)

    def do_POST(self) -> None:  # noqa: N802
        chemin = urlparse(self.path).path
        try:
            donnees = self._corps_json()
            if chemin == "/api/analyse":
                self._traiter_analyse(donnees)
            elif chemin == "/api/export":
                self._traiter_export(donnees)
            else:
                self._envoyer_json({"erreur": "Route inconnue."}, 404)
        except (ValueError, json.JSONDecodeError, KeyError) as exc:
            self._envoyer_json({"erreur": str(exc)}, 400)
        except Exception as exc:  # garde-fou : toujours une réponse JSON
            self._envoyer_json(
                {"erreur": f"Erreur interne : {type(exc).__name__} : {exc}"}, 500
            )

    def _traiter_analyse(self, donnees: dict[str, Any]) -> None:
        brut_ref = donnees.get("reference")
        if not isinstance(brut_ref, dict):
            raise ValueError("Aucun fichier de référence fourni.")
        try:
            reference = fabriquer_document(
                "reference", str(brut_ref["nom"]), str(brut_ref["texte"])
            )
        except ErreurLecture as exc:
            raise ValueError(str(exc)) from exc

        candidats = []
        erreurs: list[str] = []
        for index, brut in enumerate(donnees.get("candidats", [])):
            cle = f"cand-{index}"
            try:
                candidats.append(
                    fabriquer_document(
                        cle, str(brut["nom"]), str(brut["texte"])
                    )
                )
            except (ErreurLecture, KeyError, TypeError) as exc:
                erreurs.append(str(exc))

        lentille = str(donnees.get("lentille", "texte"))
        parametres = donnees.get("parametres") or {}
        rapport = MoteurAnalyse().analyser(reference, candidats, lentille, parametres)

        cle_ref = len(rapport.diagnostics) + 1
        for message in erreurs:
            rapport.diagnostics.append(
                Diagnostic(
                    cle=f"erreur-{cle_ref}",
                    nom="fichier non analysable",
                    langage="—",
                    score=0.0,
                    erreur=message,
                )
            )
            cle_ref += 1
        rapport.diagnostics.sort(
            key=lambda d: (d.erreur is not None, -d.score, d.nom)
        )
        self._envoyer_json({"rapport": rapport.vers_dict()})

    def _traiter_export(self, donnees: dict[str, Any]) -> None:
        rapport = Rapport.depuis_dict(donnees.get("rapport") or {})
        format_sortie = str(donnees.get("format", "json"))
        contenu, extension = exporter(rapport, format_sortie)
        octets = contenu.encode("utf-8")
        self.send_response(200)
        self.send_header(
            "Content-Type",
            {
                ".json": "application/json; charset=utf-8",
                ".csv": "text/csv; charset=utf-8",
                ".html": "text/html; charset=utf-8",
            }[extension],
        )
        self.send_header(
            "Content-Disposition",
            f'attachment; filename="atelier-web-rapport{extension}"',
        )
        self.send_header("Content-Length", str(len(octets)))
        self.end_headers()
        self.wfile.write(octets)


def demarrer(port: int = 8765, ouvrir: bool = False) -> None:
    """Lance le serveur local jusqu'à interruption (Ctrl+C)."""
    serveur = ThreadingHTTPServer(("127.0.0.1", port), _FichierSillage)
    adresse = f"http://127.0.0.1:{port}/"
    print(f"Atelier web est prêt : {adresse}")
    print("Appuyez sur Ctrl+C pour arrêter.")
    if ouvrir:
        webbrowser.open(adresse)
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt du serveur de l'atelier web.")
    finally:
        serveur.server_close()
