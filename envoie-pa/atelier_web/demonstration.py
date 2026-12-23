"""Script de démonstration et de vérification de bout en bout.

Exécution : ``python -m atelier_web.demonstration``

Il vérifie successivement :
1. les trois cas demandés (fichiers identiques, fichier renommé, fichiers
   différents) pour chacune des trois lentilles ;
2. la comparaison inter-langages (Python -> Java / C / JavaScript) ;
3. la gestion des erreurs (fichier vide, extension non prise en charge,
   contenu binaire / encodage) ;
4. les exports JSON, CSV et HTML et la présence de l'avertissement éthique ;
5. les routes HTTP de l'assistant web sur un port éphémère de 127.0.0.1.
"""

from __future__ import annotations

import csv
import io
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from . import AVERTISSEMENT
from .domaine import Rapport
from .export import exporter
from .ingest import Bibliotheque, ErreurLecture, fabriquer_document
from .lentilles import cataloguer
from .moteur import MoteurAnalyse
from .serveur import _FichierSillage

LENTILLES = ("texte", "signature", "graphe")


def _comparer(bibliotheque: Bibliotheque, ref_nom: str, cands_noms: list[str], lentille: str):
    reference = bibliotheque.exemple_par_nom(ref_nom)
    candidats = [bibliotheque.exemple_par_nom(n) for n in cands_noms]
    return MoteurAnalyse(bibliotheque).analyser(reference, candidats, lentille)


def verifier_cas_classiques(bibliotheque: Bibliotheque) -> dict[str, dict[str, float]]:
    """Identique / renommé / différents, pour chaque lentille."""
    resultats: dict[str, dict[str, float]] = {}
    noms = ("tri_bulles_copie.py", "tri_bulles_renomme.py", "pgcd.py")
    print("\n=== Cas classiques (référence : tri_bulles_ref.py) ===")
    for lentille in LENTILLES:
        rapport = _comparer(bibliotheque, "tri_bulles_ref.py", list(noms), lentille)
        scores = {d.nom: d.pourcentage for d in rapport.diagnostics}
        resultats[lentille] = scores
        print(f"  {lentille:<10}", " | ".join(f"{n}={scores[n]:6.2f}%" for n in noms))
        assert scores["tri_bulles_copie.py"] == 100.0, "identique doit donner 100 %"
        assert scores["pgcd.py"] < 50.0, "algorithme différent doit rester bas"
        assert scores["tri_bulles_copie.py"] >= scores["pgcd.py"]
        assert rapport.avertissement == AVERTISSEMENT
        for diagnostic in rapport.diagnostics:
            assert 0.0 <= diagnostic.score <= 1.0
            assert diagnostic.explication
            assert diagnostic.sous_scores
            assert diagnostic.erreur is None
    # Le renommage est détecté spécifiquement par la lentille de graphe.
    assert resultats["graphe"]["tri_bulles_renomme.py"] == 100.0
    assert resultats["texte"]["tri_bulles_renomme.py"] < 10.0
    return resultats


def verifier_inter_langages(bibliotheque: Bibliotheque) -> None:
    print("\n=== Inter-langages (référence Python -> Java / C / JS) ===")
    cands = ["TriBolles.java", "bubble_sort.c", "bubble_sort.js"]
    for lentille in LENTILLES:
        rapport = _comparer(bibliotheque, "tri_bulles_ref.py", cands, lentille)
        print(
            f"  {lentille:<10}",
            " | ".join(f"{d.nom}={d.pourcentage:6.2f}%" for d in rapport.diagnostics),
        )
        assert all(d.langage != "python" for d in rapport.diagnostics)
        assert all(d.erreur is None for d in rapport.diagnostics)


def verifier_erreurs() -> None:
    print("\n=== Gestion des erreurs ===")
    cas = [
        ("vide.py", "   \n\t  "),
        ("inconnu.txt", "print('bonjour')"),
        ("binaire.py", "\x00\x01\x02\x00"),
    ]
    for nom, texte in cas:
        try:
            fabriquer_document("test", nom, texte)
        except ErreurLecture as exc:
            print(f"  {nom:<16} -> {exc}")
        else:
            raise AssertionError(f"{nom} aurait dû être refusé")
    print("  fichier inexistant ->", end=" ")
    try:
        Bibliotheque().lire_fichier("atelier_web/exemples/inexistant.py")
    except ErreurLecture as exc:
        print(exc)
    else:
        raise AssertionError("fichier inexistant accepté")


def verifier_exports(bibliotheque: Bibliotheque) -> None:
    print("\n=== Exports ===")
    rapport = _comparer(
        bibliotheque,
        "tri_bulles_ref.py",
        ["tri_bulles_copie.py", "tri_bulles_renomme.py", "pgcd.py"],
        "signature",
    )
    for fmt in ("json", "csv", "html"):
        contenu, extension = exporter(rapport, fmt)
        assert AVERTISSEMENT in contenu, f"avertissement absent de l'export {fmt}"
        if fmt == "json":
            charge = json.loads(contenu)
            assert charge["outil"] == "atelier_web"
            assert len(charge["diagnostics"]) == 3
        elif fmt == "csv":
            lignes = list(csv.DictReader(io.StringIO(contenu.lstrip("\ufeff")), delimiter=";"))
            assert len(lignes) == 3 and "score_pct" in lignes[0]
        else:
            assert "<!doctype html>" in contenu and "<table>" in contenu
        print(f"  {fmt:<5} {extension} : {len(contenu.encode('utf-8'))} octets — OK")


def _get(url: str) -> tuple[int, bytes]:
    with urllib.request.urlopen(url, timeout=10) as reponse:
        return reponse.status, reponse.read()


def _post(url: str, donnees: dict) -> tuple[int, bytes]:
    requete = urllib.request.Request(
        url,
        data=json.dumps(donnees, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(requete, timeout=20) as reponse:
        return reponse.status, reponse.read()


def verifier_http(bibliotheque: Bibliotheque) -> None:
    print("\n=== Serveur local (API et interface) ===")
    serveur = ThreadingHTTPServer(("127.0.0.1", 0), _FichierSillage)
    port = serveur.server_address[1]
    thread = threading.Thread(target=serveur.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        for route in ("/", "/static/app.js", "/static/style.css", "/api/lentilles", "/api/exemples"):
            statut, corps = _get(base + route)
            assert statut == 200 and len(corps) > 0
            print(f"  GET  {route:<20} -> {statut} ({len(corps)} o)")
        catalogue = json.loads(_get(base + "/api/lentilles")[1])
        assert len(catalogue["lentilles"]) == len(cataloguer())
        exemples = json.loads(_get(base + "/api/exemples")[1])
        assert len(exemples["documents"]) == 9

        ref = bibliotheque.exemple_par_nom("tri_bulles_ref.py").vers_dict()
        cands = [
            Bibliotheque().exemple_par_nom(n).vers_dict()
            for n in ("tri_bulles_copie.py", "tri_bulles_renomme.py", "pgcd.py")
        ]
        statut, corps = _post(
            base + "/api/analyse",
            {"reference": ref, "candidats": cands, "lentille": "graphe", "parametres": {}},
        )
        rapport = json.loads(corps)["rapport"]
        assert statut == 200 and rapport["diagnostics"][0]["pourcentage"] == 100.0
        print(f"  POST /api/analyse       -> {statut} ({len(rapport['diagnostics'])} diagnostics)")

        for fmt, type_attendu in (("json", b'"outil"'), ("csv", b"score_pct"), ("html", b"<!doctype html>")):
            statut, corps = _post(base + "/api/export", {"rapport": rapport, "format": fmt})
            assert statut == 200 and type_attendu in corps
            print(f"  POST /api/export {fmt:<4} -> {statut} ({len(corps)} o)")
    finally:
        serveur.shutdown()
        serveur.server_close()


def main() -> int:
    bibliotheque = Bibliotheque()
    chargement = bibliotheque.exemples()
    assert not chargement.erreurs, f"Corpus incomplet : {chargement.erreurs}"
    print(f"Atelier web — démonstration ({len(chargement.documents)} fichiers d'exemple)")
    verifier_cas_classiques(bibliotheque)
    verifier_inter_langages(bibliotheque)
    verifier_erreurs()
    verifier_exports(bibliotheque)
    verifier_http(bibliotheque)
    print("\nToutes les vérifications sont passées (OK).")
    print(f"Rappel : {AVERTISSEMENT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
