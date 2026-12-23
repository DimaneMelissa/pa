"""Point d'entrée de l'application desktop et auto-test de l'exécutable."""

from __future__ import annotations

import argparse
import ctypes
import json
import sys
import tempfile
import traceback
from pathlib import Path


def _bootstrap_paths() -> None:
    """Rend les paquets ``desktop`` et ``similarity`` importables."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
        if str(base) not in sys.path:
            sys.path.insert(0, str(base))
    else:
        root = Path(__file__).resolve().parents[1]
        for candidate in (root, root / "bibliotheque"):
            if str(candidate) not in sys.path:
                sys.path.insert(0, str(candidate))


def _enable_high_dpi() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(  # type: ignore[attr-defined]
            "DetecteurSimilarite.ApplicationBureau"
        )
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()  # type: ignore[attr-defined]
        except Exception:
            pass


def _self_test(output: str) -> int:
    """Vérifie les imports, les grammaires et deux comparaisons.

    Utilisé après la construction de l'exécutable : le résultat est écrit dans
    un fichier JSON, ce qui fonctionne même pour une application sans console.
    """
    payload: dict[str, object] = {"ok": False, "frozen": bool(getattr(sys, "frozen", False))}
    try:
        from similarite import compare
        from similarite.languages import available_languages
        from similarite.preprocess import read_source

        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
        root = base / "jeux_essai" / "modified"
        reference = read_source(root / "bubble_sort_ref.py")
        candidate = read_source(root / "bubble_sort_modified.py")
        level1 = compare(reference, candidate, level=1)
        level2 = compare(reference, candidate, level=2)
        level3 = compare(reference, candidate, level=3)
        payload.update(
            {
                "ok": True,
                "languages": available_languages(),
                "scores": {
                    "level1": round(level1.score, 6),
                    "level2": round(level2.score, 6),
                    "level3": round(level3.score, 6),
                },
                "fragments": {
                    "level1": len(level1.matches),
                    "level2": len(level2.matches),
                    "level3": len(level3.matches),
                },
            }
        )
    except Exception as exc:
        payload["error"] = f"{type(exc).__name__}: {exc}"
        payload["traceback"] = traceback.format_exc()

    destination = Path(output) if output else Path(tempfile.gettempdir()) / "similarity_self_test.json"
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError:
        return 1
    return 0 if payload.get("ok") else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="DetecteurDeSimilarite",
        description="Interface graphique du détecteur de similarité de codes sources.",
    )
    parser.add_argument(
        "--self-test",
        nargs="?",
        const="",
        metavar="FICHIER_JSON",
        help="Exécute un auto-test sans interface et écrit le résultat en JSON.",
    )
    args = parser.parse_args(argv)

    _bootstrap_paths()
    if args.self_test is not None:
        return _self_test(args.self_test)

    _enable_high_dpi()

    from tkinter import messagebox

    from application_bureau.app import SimilarityApp

    app = SimilarityApp()

    def _report_exception(exc_type, exc_value, exc_tb) -> None:
        details = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        messagebox.showerror(
            "Erreur inattendue",
            f"Une erreur est survenue :\n\n{exc_value}\n\n"
            "L'application reste utilisable. Détail technique :\n\n"
            + details[-2500:],
        )

    app.report_callback_exception = _report_exception  # type: ignore[assignment]
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
