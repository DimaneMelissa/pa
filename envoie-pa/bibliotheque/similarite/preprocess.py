"""Prétraitement des sources : lecture, normalisation, commentaires.

Toutes les fonctions conservent autant que possible les numéros de ligne
d'origine, car les fragments similaires doivent pointer vers les fichiers
réels et non vers une version nettoyée.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Iterable

from .languages import canonical_language

_NEWLINE_RE = re.compile(r"\r\n?")
_MULTI_SPACE_RE = re.compile(r"[ \t\f\v]+")

# Types Pygments considérés comme des commentaires.
_PYGMENTS_COMMENT_PREFIX = "Comment"

# Repli sans Pygments : commentaires //, /* */, # (hors chaînes, de façon
# approximative mais suffisante pour un tokenizer de secours).
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_LINE_COMMENT_RE = re.compile(r"(?m)(?<!:)//[^\n]*|(?<![:\w])#[^\n]*")


def read_source(path: str | Path) -> str:
    """Lit un fichier source en essayant plusieurs encodages.

    L'UTF-8 (avec ou sans BOM) est privilégié, puis Latin-1. Les caractères
    invalides sont remplacés afin de ne jamais faire échouer l'analyse.
    """
    raw = Path(path).read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def normalize_newlines(text: str) -> str:
    """Convertit CRLF / CR en LF et retire un éventuel BOM."""
    if text.startswith("\ufeff"):
        text = text[1:]
    return _NEWLINE_RE.sub("\n", text)


def normalize_unicode(text: str) -> str:
    """Normalise les caractères Unicode (NFC) sans changer les lignes."""
    return unicodedata.normalize("NFC", text)


def collapse_spaces(line: str) -> str:
    """Réduit les espaces internes, sans toucher au contenu utile."""
    return _MULTI_SPACE_RE.sub(" ", line).strip()


def _strip_comments_pygments(text: str, language: str | None) -> str:
    """Supprime les commentaires en préservant les sauts de ligne."""
    try:
        from pygments import lex
        from pygments.lexers import get_lexer_by_name
        from pygments.token import Comment
    except Exception:  # pragma: no cover - dépendance optionnelle
        return strip_comments_regex(text)

    lexer_name = {
        "python": "python",
        "java": "java",
        "c": "c",
        "cpp": "cpp",
        "javascript": "javascript",
        "js": "javascript",
    }.get(canonical_language(language) or "")
    if lexer_name is None:
        return strip_comments_regex(text)

    try:
        lexer = get_lexer_by_name(lexer_name, stripnl=False, ensurenl=False)
        pieces: list[str] = []
        for token_type, value in lex(text, lexer):
            if token_type in Comment or token_type.parent is Comment:
                # On garde uniquement les retours à la ligne du commentaire.
                pieces.append("\n" * value.count("\n"))
            else:
                pieces.append(value)
        return "".join(pieces)
    except Exception:  # pragma: no cover - lexer exotique
        return strip_comments_regex(text)


def strip_comments_regex(text: str) -> str:
    """Repli de suppression de commentaires par expressions régulières."""
    text = _BLOCK_COMMENT_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    # On protège grossièrement les chaînes pour ne pas couper les URL.
    strings: list[str] = []

    def _protect(match: re.Match[str]) -> str:
        strings.append(match.group(0))
        return f"\x00{len(strings) - 1}\x00"

    text = re.sub(r"'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"", _protect, text)
    text = _LINE_COMMENT_RE.sub("", text)
    text = re.sub(r"\x00(\d+)\x00", lambda m: strings[int(m.group(1))], text)
    return text


def strip_comments(text: str, language: str | None = None) -> str:
    """Supprime les commentaires tout en conservant le nombre de lignes."""
    text = normalize_newlines(text)
    try:
        result = _strip_comments_pygments(text, language)
    except Exception:  # pragma: no cover
        result = strip_comments_regex(text)
    return normalize_newlines(result)


def strip_string_contents(text: str) -> str:
    """Remplace le contenu des chaînes par des marqueurs vides.

    Les guillemets sont conservés, ce qui permet de garder la structure.
    """
    pattern = re.compile(r"('(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\")")

    def _replace(match: re.Match[str]) -> str:
        value = match.group(0)
        quote = value[0]
        return quote + quote

    return pattern.sub(_replace, text)


def normalized_lines(
    text: str,
    *,
    language: str | None = None,
    ignore_comments: bool = False,
    ignore_blank: bool = True,
    collapse: bool = True,
) -> list[str]:
    """Retourne les lignes prétraitées du source.

    Parameters
    ----------
    ignore_comments:
        Supprime les commentaires avant la comparaison textuelle.
    ignore_blank:
        Retire les lignes vides (après nettoyage).
    collapse:
        Réduit les espaces internes et supprime les espaces de bord.
    """
    text = normalize_unicode(normalize_newlines(text))
    if ignore_comments:
        text = strip_comments(text, language)
    lines = text.split("\n")
    if collapse:
        lines = [collapse_spaces(line) for line in lines]
    else:
        lines = [line.rstrip() for line in lines]
    if ignore_blank:
        lines = [line for line in lines if line]
    return lines


def numbered_lines(
    text: str,
    *,
    language: str | None = None,
    ignore_comments: bool = False,
    ignore_blank: bool = True,
    collapse: bool = True,
) -> list[tuple[int, str]]:
    """Comme :func:`normalized_lines`, mais conserve le numéro de ligne (1-based)."""
    text = normalize_unicode(normalize_newlines(text))
    if ignore_comments:
        text = strip_comments(text, language)
    numbered: list[tuple[int, str]] = []
    for number, line in enumerate(text.split("\n"), start=1):
        cleaned = collapse_spaces(line) if collapse else line.rstrip()
        if ignore_blank and not cleaned:
            continue
        numbered.append((number, cleaned))
    return numbered


def normalized_text(
    text: str,
    *,
    language: str | None = None,
    ignore_comments: bool = False,
    ignore_blank: bool = True,
    collapse: bool = True,
) -> str:
    """Texte normalisé, lignes jointes par ``\\n``."""
    return "\n".join(
        normalized_lines(
            text,
            language=language,
            ignore_comments=ignore_comments,
            ignore_blank=ignore_blank,
            collapse=collapse,
        )
    )


def line_offsets(text: str) -> list[int]:
    """Offsets de début de chaque ligne (1-based via l'index + 1)."""
    text = normalize_newlines(text)
    offsets = [0]
    for match in re.finditer("\n", text):
        offsets.append(match.end())
    return offsets


def line_of_offset(text: str, offset: int) -> int:
    """Numéro de ligne (1-based) d'un offset caractère."""
    offsets = line_offsets(text)
    lo, hi = 0, len(offsets) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if offsets[mid] <= offset:
            lo = mid + 1
        else:
            hi = mid - 1
    return max(1, hi + 1)


def ensure_trailing_newline(text: str) -> str:
    """Ajoute un saut de ligne final s'il manque (utile pour l'affichage)."""
    return text if text.endswith("\n") else text + "\n"


def first_non_empty_line(text: str) -> str:
    """Première ligne non vide, utilisée pour les heuristiques de langage."""
    for line in normalize_newlines(text).split("\n"):
        if line.strip():
            return line.strip()
    return ""


def preview(text: str, limit: int = 120) -> str:
    """Aperçu d'une ligne, utile dans les rapports."""
    line = first_non_empty_line(text)
    return line if len(line) <= limit else line[: limit - 1] + "…"


def common_prefix_lines(lines: Iterable[str]) -> list[str]:
    """Plus long préfixe commun de lignes (utilitaire de diagnostic)."""
    materialized = list(lines)
    if not materialized:
        return []
    prefix = list(materialized[0])
    for line in materialized[1:]:
        size = 0
        for a, b in zip(prefix, line):
            if a != b:
                break
            size += 1
        prefix = prefix[:size]
        if not prefix:
            break
    return prefix
