"""Détection du langage et chargement des grammaires tree-sitter.

Les grammaires sont chargées paresseusement. Si une grammaire n'est pas
installée, ``get_tree_sitter_language`` renvoie ``None`` et les modules
appelants activent leur repli (Pygments / expressions régulières).
"""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Any

SUPPORTED_LANGUAGES: tuple[str, ...] = (
    "python",
    "java",
    "c",
    "cpp",
    "javascript",
)

LANGUAGE_LABELS: dict[str, str] = {
    "python": "Python",
    "java": "Java",
    "c": "C",
    "cpp": "C++",
    "javascript": "JavaScript",
}

EXTENSION_MAP: dict[str, str] = {
    ".py": "python",
    ".pyw": "python",
    ".pyi": "python",
    ".java": "java",
    ".c": "c",
    ".h": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".cxx": "cpp",
    ".c++": "cpp",
    ".hpp": "cpp",
    ".hh": "cpp",
    ".hxx": "cpp",
    ".h++": "cpp",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascript",
}

_ALIASES: dict[str, str] = {
    "py": "python",
    "python3": "python",
    "python2": "python",
    "java": "java",
    "c": "c",
    "h": "c",
    "cpp": "cpp",
    "c++": "cpp",
    "cxx": "cpp",
    "cc": "cpp",
    "js": "javascript",
    "javascript": "javascript",
    "node": "javascript",
    "jsx": "javascript",
}

_PYGMENTS_NAMES: dict[str, str] = {
    "python": "python",
    "java": "java",
    "c": "c",
    "cpp": "cpp",
    "javascript": "javascript",
}

_TREE_SITTER_MODULES: dict[str, str] = {
    "python": "tree_sitter_python",
    "java": "tree_sitter_java",
    "c": "tree_sitter_c",
    "cpp": "tree_sitter_cpp",
    "javascript": "tree_sitter_javascript",
}

_PYGMENTS_TO_LANGUAGE: dict[str, str] = {
    "python": "python",
    "java": "java",
    "c": "c",
    "cpp": "cpp",
    "javascript": "javascript",
}


def canonical_language(language: str | None) -> str | None:
    """Normalise un nom de langage (``js`` → ``javascript``, ``c++`` → ``cpp``)."""
    if not language:
        return None
    key = language.strip().lower()
    if key in _ALIASES:
        return _ALIASES[key]
    if key in SUPPORTED_LANGUAGES:
        return key
    return None


def language_label(language: str | None) -> str:
    """Libellé lisible d'un langage."""
    canonical = canonical_language(language)
    if canonical is None:
        return "Inconnu"
    return LANGUAGE_LABELS.get(canonical, canonical)


def detect_language(path: str | Path | None, text: str | None = None) -> str | None:
    """Détecte le langage à partir de l'extension, du shebang ou de Pygments.

    L'extension est la source la plus fiable. Le contenu n'est analysé qu'en
    l'absence d'extension reconnue.
    """
    if path is not None:
        suffix = Path(path).suffix.lower()
        if suffix in EXTENSION_MAP:
            return EXTENSION_MAP[suffix]

    if text:
        import re

        first_lines = "\n".join(text.split("\n")[:3])
        lower = first_lines.lower()
        if "#!/usr/bin/env python" in lower or "#!/usr/bin/python" in lower:
            return "python"
        if "#!/usr/bin/env node" in lower or "#!/usr/bin/node" in lower:
            return "javascript"

        # Heuristiques de contenu : plus fiables que Pygments sur des extraits
        # courts (Pygments confond facilement Python et C). L'ordre compte :
        # les marqueurs très spécifiques (imports Java, #include) passent avant
        # les motifs génériques (import Python).
        if re.search(r"\bSystem\.(?:out|err)\b|\bpublic\s+(?:static\s+)?class\b", text):
            return "java"
        if re.search(r"(?m)^\s*package\s+[\w.]+\s*;", text):
            return "java"
        if re.search(r"(?m)^\s*import\s+(?:java|javax|org)\.[\w.*]+\s*;", text):
            return "java"
        if re.search(r"#\s*include\s*[<\"]", text):
            if re.search(r"\bstd::|\busing\s+namespace\b|\btemplate\s*<", text):
                return "cpp"
            return "c"
        if re.search(r"\bconsole\.\w+\s*\(", text) or re.search(
            r"(?m)^\s*(?:const|let|var)\s+\w+\s*=", text
        ):
            return "javascript"
        if re.search(r"(?m)^\s*import\s+.+\s+from\s+['\"]", text) or re.search(
            r"\brequire\s*\(", text
        ):
            return "javascript"
        if re.search(r"\bfunction\s+\w+\s*\(", text) or "=>" in text:
            return "javascript"
        if re.search(r"(?m)^\s*(?:async\s+)?def\s+\w+\s*\(", text):
            return "python"
        if re.search(r"(?m)^\s*from\s+[\w.]+\s+import\b", text):
            return "python"
        if re.search(r"(?m)^\s*import\s+[\w.]+(?:\s+as\s+\w+)?\s*$", text):
            return "python"
        if re.search(r"\b(?:public|private|protected)\s+(?:static\s+)?[A-Za-z_]\w*", text):
            return "java"
        if re.search(r"\bprintf\s*\(", text) and re.search(r"\b(?:int|void)\s+main\b", text):
            return "c"
        try:
            from pygments.lexers import guess_lexer

            guessed = guess_lexer(text[:8000]).name.lower()
            for name, language in _PYGMENTS_TO_LANGUAGE.items():
                if name in guessed:
                    return language
        except Exception:
            pass
    return None


def extension_for(language: str) -> str:
    """Extension canonique d'un langage (pour l'export / les échantillons)."""
    return {
        "python": ".py",
        "java": ".java",
        "c": ".c",
        "cpp": ".cpp",
        "javascript": ".js",
    }.get(canonical_language(language) or "", ".txt")


def pygments_lexer_name(language: str | None) -> str | None:
    """Nom du lexer Pygments associé, ou ``None``."""
    canonical = canonical_language(language)
    return _PYGMENTS_NAMES.get(canonical) if canonical else None


@functools.lru_cache(maxsize=8)
def get_tree_sitter_language(language: str) -> Any | None:
    """Charge une ``tree_sitter.Language``, avec cache.

    ``tree_sitter_languages`` n'est pas requis : les paquets individuels sont
    utilisés. Retourne ``None`` si tree-sitter ou la grammaire manque.
    """
    canonical = canonical_language(language)
    if canonical is None:
        return None
    module_name = _TREE_SITTER_MODULES.get(canonical)
    if module_name is None:
        return None
    try:
        import importlib

        from tree_sitter import Language

        module = importlib.import_module(module_name)
        capsule = module.language()
        return Language(capsule)
    except Exception:
        return None


def tree_sitter_available(language: str | None = None) -> bool:
    """Indique si tree-sitter peut analyser le langage demandé."""
    if language is None:
        return any(get_tree_sitter_language(lang) is not None for lang in SUPPORTED_LANGUAGES)
    return get_tree_sitter_language(language) is not None


def available_languages() -> list[str]:
    """Langages effectivement utilisables avec tree-sitter dans cet environnement."""
    return [lang for lang in SUPPORTED_LANGUAGES if get_tree_sitter_language(lang) is not None]


def supported_extensions() -> set[str]:
    """Ensemble des extensions reconnues (minuscules, avec le point)."""
    return set(EXTENSION_MAP)


def is_supported_source(path: str | Path) -> bool:
    """Vrai si l'extension du fichier est prise en charge."""
    return Path(path).suffix.lower() in EXTENSION_MAP
