"""Niveau 2 — similarité de tokens normalisés.

Pipeline :

1. tokenisation (Pygments, repli expressions régulières) et suppression des
   commentaires ;
2. normalisation : identifiants → ``ID``, nombres → ``NUM``, chaînes → ``STR``,
   mots-clés conservés ;
3. hachage Rabin-Karp des k-grammes ;
4. empreintes Winnowing (fenêtre glissante, minimum) pour une signature
   robuste au bruit local ;
5. Greedy String Tiling (GST) pour couvrir les tokens communs indépendamment
   de l'ordre, puis remappage des tuiles sur les lignes source ;
6. option : appariement (hongrois si SciPy est présent, glouton sinon) des
   fonctions détectées par l'AST.
"""

from __future__ import annotations

import re
import zlib
from collections import Counter, deque
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

from .languages import canonical_language, detect_language, pygments_lexer_name
from .models import Match, Result, clamp01, merge_matches, weighted_average
from .preprocess import normalize_newlines

DEFAULT_WEIGHTS: dict[str, float] = {
    "gst": 0.55,
    "winnowing": 0.30,
    "functions": 0.15,
}
DEFAULT_WEIGHTS_NO_FUNCTIONS: dict[str, float] = {
    "gst": 0.65,
    "winnowing": 0.35,
}

_MOD = 2**32
_BASE = 257

_IDENTIFIER_RE = re.compile(r"[A-Za-z_$][\w$]*")
_NUMBER_RE = re.compile(
    r"0[xX][0-9a-fA-F]+|0[bB][01]+|"
    r"(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?[fFlLuU]*"
)
_MULTI_OPERATOR_RE = re.compile(
    r">>>=|<<=|>>=|\*\*=|//=|===|!==|>>>|\.\.\.|=>|::|->|"
    r"\+=|-=|\*=|/=|%=|&=|\|=|\^=|==|!=|<=|>=|&&|\|\||\+\+|--|"
    r"\*\*|//|<<|>>|[+\-*/%&|^~!=<>]=?"
)


@dataclass(frozen=True, slots=True)
class Token:
    """Token normalisé avec sa ligne d'origine (1-based)."""

    kind: str
    value: str
    line: int


@dataclass(frozen=True, slots=True)
class Tile:
    """Tuile GST : position et longueur dans les deux séquences."""

    ref_start: int
    cand_start: int
    length: int


@dataclass(frozen=True, slots=True)
class KGram:
    value: int
    start: int
    length: int


# ---------------------------------------------------------------------------
# Tokenisation
# ---------------------------------------------------------------------------

_KEYWORD_SETS: dict[str, set[str]] = {
    "python": {
        "False", "None", "True", "and", "as", "assert", "async", "await",
        "break", "class", "continue", "def", "del", "elif", "else", "except",
        "finally", "for", "from", "global", "if", "import", "in", "is",
        "lambda", "nonlocal", "not", "or", "pass", "raise", "return", "try",
        "while", "with", "yield", "match", "case",
    },
    "java": {
        "abstract", "assert", "boolean", "break", "byte", "case", "catch",
        "char", "class", "const", "continue", "default", "do", "double",
        "else", "enum", "extends", "final", "finally", "float", "for", "goto",
        "if", "implements", "import", "instanceof", "int", "interface", "long",
        "native", "new", "package", "private", "protected", "public", "return",
        "short", "static", "strictfp", "super", "switch", "synchronized",
        "this", "throw", "throws", "transient", "try", "void", "volatile",
        "while", "true", "false", "null", "var", "record", "sealed", "permits",
        "yield",
    },
    "c": {
        "auto", "break", "case", "char", "const", "continue", "default", "do",
        "double", "else", "enum", "extern", "float", "for", "goto", "if",
        "inline", "int", "long", "register", "restrict", "return", "short",
        "signed", "sizeof", "static", "struct", "switch", "typedef", "union",
        "unsigned", "void", "volatile", "while", "_Bool", "_Complex",
        "_Imaginary", "true", "false", "NULL",
    },
    "javascript": {
        "async", "await", "break", "case", "catch", "class", "const",
        "continue", "debugger", "default", "delete", "do", "else", "export",
        "extends", "false", "finally", "for", "function", "if", "import", "in",
        "instanceof", "let", "new", "null", "of", "return", "static", "super",
        "switch", "this", "throw", "true", "try", "typeof", "undefined", "var",
        "void", "while", "with", "yield",
    },
}
_KEYWORD_SETS["cpp"] = _KEYWORD_SETS["c"] | {
    "class", "namespace", "template", "typename", "public", "private",
    "protected", "virtual", "override", "new", "delete", "using", "try",
    "catch", "throw", "bool", "nullptr", "constexpr", "auto", "decltype",
    "noexcept", "friend", "operator", "this",
}


def _mots_cles_langage(language: str | None) -> set[str]:
    canonical = canonical_language(language)
    return _KEYWORD_SETS.get(canonical or "", set())


def _decouper_regex(text: str, language: str | None) -> list[Token]:
    """Tokenizer de secours lorsque Pygments est indisponible."""
    canonical = canonical_language(language)
    line = 1
    tokens: list[Token] = []
    keywords = _mots_cles_langage(canonical)

    # On construit un motif complet, ordonné du plus spécifique au plus général.
    # Les groupes sont compilés sans drapeau global (pas de ``(?m)`` interne).
    comment_parts = (
        [r"/\*[\s\S]*?\*/", r"//[^\n]*"] if canonical != "python" else []
    )
    if canonical in {"python", None}:
        comment_parts.append(r"#[^\n]*")
    strings = (
        r"(?:[rRbBuUfF]{0,2})(?:'''[\s\S]*?'''|\"\"\"[\s\S]*?\"\"\"|"
        r"'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\")"
    )
    pattern = re.compile(
        "|".join(
            [
                *(f"(?P<comment_{i}>{part})" for i, part in enumerate(comment_parts)),
                f"(?P<string>{strings})",
                f"(?P<number>{_NUMBER_RE.pattern})",
                f"(?P<identifier>{_IDENTIFIER_RE.pattern})",
                f"(?P<operator>{_MULTI_OPERATOR_RE.pattern})",
                r"(?P<space>\s+)",
                r"(?P<other>.)",
            ]
        ),
        re.DOTALL,
    )
    for match in pattern.finditer(text):
        kind = match.lastgroup or ""
        value = match.group(0)
        if kind.startswith("comment"):
            line += value.count("\n")
            continue
        if kind == "space":
            line += value.count("\n")
            continue
        if kind == "string":
            tokens.append(Token("STR", "STR", line))
        elif kind == "number":
            tokens.append(Token("NUM", "NUM", line))
        elif kind == "identifier":
            if value in keywords:
                tokens.append(Token("KEYWORD", value, line))
            else:
                tokens.append(Token("ID", "ID", line))
        elif kind == "operator":
            tokens.append(Token("OP", value, line))
        else:
            if not value.isspace():
                tokens.append(Token("PUNCT", value, line))
        line += value.count("\n")
    return tokens


def _decouper_pygments(text: str, language: str | None) -> list[Token] | None:
    lexer_name = pygments_lexer_name(language)
    if lexer_name is None:
        return None
    try:
        from pygments import lex
        from pygments.lexers import get_lexer_by_name
        from pygments.token import (
            Comment,
            Keyword,
            Name,
            Number,
            Operator,
            Punctuation,
            String,
            Text,
            Whitespace,
        )
    except Exception:  # pragma: no cover - dépendance absente
        return None

    try:
        lexer = get_lexer_by_name(lexer_name, stripnl=False, ensurenl=False)
        tokens: list[Token] = []
        line = 1
        for token_type, value in lex(text, lexer):
            if not value:
                continue
            if token_type in Comment or token_type.parent is Comment:
                line += value.count("\n")
                continue
            if token_type in Whitespace or token_type in Text:
                line += value.count("\n")
                continue
            if token_type in String or token_type.parent is String:
                tokens.append(Token("STR", "STR", line))
            elif token_type in Number or token_type.parent is Number:
                tokens.append(Token("NUM", "NUM", line))
            elif token_type in Keyword or token_type.parent is Keyword:
                tokens.append(Token("KEYWORD", value, line))
            elif token_type in Operator or token_type.parent is Operator:
                if token_type in Operator.Word:
                    tokens.append(Token("KEYWORD", value, line))
                else:
                    tokens.append(Token("OP", value, line))
            elif token_type in Punctuation or token_type.parent is Punctuation:
                tokens.append(Token("PUNCT", value, line))
            elif token_type in Name or token_type.parent is Name:
                tokens.append(Token("ID", "ID", line))
            else:
                # Textes exotiques, préprocesseur, etc. : ignorés.
                line += value.count("\n")
                continue
            line += value.count("\n")
        return tokens
    except Exception:
        return None


def decouper_en_jetons(text: str, language: str | None = None) -> list[Token]:
    """Tokenise et normalise un source.

    Les commentaires et les espaces sont supprimés. Les identifiants, nombres
    et chaînes deviennent respectivement ``ID``, ``NUM`` et ``STR``. Les
    mots-clés sont conservés afin de garder la structure du langage.
    """
    text = normalize_newlines(text)
    if not text.strip():
        return []
    tokens = _decouper_pygments(text, language)
    if tokens is None:
        tokens = _decouper_regex(text, language)
    return tokens


def valeurs_normalisees(tokens: Sequence[Token]) -> list[str]:
    """Séquence de valeurs normalisées (pour GST et k-grammes)."""
    return [token.value for token in tokens]


# ---------------------------------------------------------------------------
# Hachage Rabin-Karp et Winnowing
# ---------------------------------------------------------------------------


def hachages_k_grammes(values: Sequence[str], k: int) -> list[KGram]:
    """Hache les k-grammes avec une fenêtre glissante de Rabin-Karp."""
    if k <= 0:
        raise ValueError("k doit être supérieur à 0")
    n = len(values)
    if n < k:
        return []
    # CRC32 : déterministe d'une exécution à l'autre (contrairement à hash()).
    codes = [zlib.crc32(value.encode("utf-8")) for value in values]
    high = pow(_BASE, k - 1, _MOD)
    window_hash = 0
    for code in codes[:k]:
        window_hash = (window_hash * _BASE + code) % _MOD
    grams = [KGram(window_hash, 0, k)]
    for start in range(1, n - k + 1):
        outgoing = codes[start - 1]
        incoming = codes[start + k - 1]
        window_hash = (
            (window_hash - outgoing * high) * _BASE + incoming
        ) % _MOD
        grams.append(KGram(window_hash, start, k))
    return grams


def selectionner_empreintes_winnowing(hashes: Sequence[int], window: int) -> set[int]:
    """Sélectionne les empreintes Winnowing d'une séquence de hachages.

    Dans chaque fenêtre de ``window`` hachages, le minimum est retenu (le plus
    à droite en cas d'égalité). Pour une séquence plus courte que la fenêtre,
    tous les hachages sont conservés afin de ne pas perdre d'information.
    """
    if window <= 0:
        raise ValueError("window doit être supérieur à 0")
    if not hashes:
        return set()
    if len(hashes) <= window:
        return set(hashes)

    fingerprints: set[int] = set()
    candidates: deque[int] = deque()
    for index, value in enumerate(hashes):
        while candidates and hashes[candidates[-1]] >= value:
            candidates.pop()
        candidates.append(index)
        if candidates[0] <= index - window:
            candidates.popleft()
        if index >= window - 1:
            fingerprints.add(hashes[candidates[0]])
    return fingerprints


def indice_jaccard_ensembles(a: Iterable[Any], b: Iterable[Any]) -> float:
    """Jaccard sur deux ensembles ; deux ensembles vides valent 1."""
    set_a, set_b = set(a), set(b)
    if not set_a and not set_b:
        return 1.0
    if not set_a or not set_b:
        return 0.0
    return len(set_a & set_b) / len(set_a | set_b)


def indice_jaccard_multiensembles(a: Sequence[str], b: Sequence[str]) -> float:
    """Jaccard sur des multi-ensembles (compteurs)."""
    counter_a, counter_b = Counter(a), Counter(b)
    if not counter_a and not counter_b:
        return 1.0
    if not counter_a or not counter_b:
        return 0.0
    intersection = sum((counter_a & counter_b).values())
    union = sum((counter_a | counter_b).values())
    return intersection / union if union else 1.0


# ---------------------------------------------------------------------------
# Greedy String Tiling
# ---------------------------------------------------------------------------


def pavage_glouton_jetons(
    ref: Sequence[str],
    cand: Sequence[str],
    min_length: int = 5,
) -> list[Tile]:
    """Greedy String Tiling (style JPlag).

    À chaque passe, la plus longue sous-séquence commune de tokens encore non
    marqués est extraite, puis marquée. L'algorithme est glouton : il ne
    garantit pas l'optimum global, mais il est robuste aux déplacements de
    blocs et n'impose aucun ordre global entre les tuiles.

    Complexité : O(passes × |ref| × |cand|). Pour de très gros fichiers, le
    paramètre ``max_cells`` permet de basculer sur un appariement par blocs
    (voir :func:`_repli_pavage_glouton`).
    """
    n, m = len(ref), len(cand)
    if n == 0 or m == 0:
        return []
    min_length = max(1, min(min_length, n, m))
    marked_ref = bytearray(n)
    marked_cand = bytearray(m)
    tiles: list[Tile] = []

    while True:
        best_length = 0
        best_ref = 0
        best_cand = 0
        previous = [0] * (m + 1)
        for i in range(n - 1, -1, -1):
            current = [0] * (m + 1)
            if not marked_ref[i]:
                ref_value = ref[i]
                for j in range(m - 1, -1, -1):
                    if not marked_cand[j] and ref_value == cand[j]:
                        length = 1 + previous[j + 1]
                        current[j] = length
                        if length > best_length:
                            best_length = length
                            best_ref = i
                            best_cand = j
            previous = current
        if best_length < min_length:
            break
        for offset in range(best_length):
            marked_ref[best_ref + offset] = 1
            marked_cand[best_cand + offset] = 1
        tiles.append(Tile(best_ref, best_cand, best_length))

    return tiles


def _repli_pavage_glouton(
    ref: Sequence[str], cand: Sequence[str], min_length: int
) -> list[Tile]:
    """Repli pour très gros fichiers : blocs communs via ``difflib``.

    Les tuiles restent indépendantes, mais l'ordre global est utilisé. Ce
    mode est signalé dans les détails (``gst_mode = 'difflib-fallback'``).
    """
    import difflib

    matcher = difflib.SequenceMatcher(None, list(ref), list(cand), autojunk=False)
    tiles = [
        Tile(block.a, block.b, block.size)
        for block in matcher.get_matching_blocks()
        if block.size >= min_length
    ]
    return tiles


def couverture_pavage(tiles: Sequence[Tile], ref_length: int, cand_length: int) -> float:
    """Couverture symétrique : ``2 × tokens appariés / (|A| + |B|)``."""
    if ref_length == 0 and cand_length == 0:
        return 1.0
    if ref_length == 0 or cand_length == 0:
        return 0.0
    # En GST, les tuiles ne se chevauchent pas : la somme des longueurs est
    # le nombre de tokens marqués dans chaque séquence.
    matched = sum(tile.length for tile in tiles)
    return clamp01(2.0 * matched / (ref_length + cand_length))


# ---------------------------------------------------------------------------
# Appariement de fonctions
# ---------------------------------------------------------------------------


def _affectation_gloutonne(similarities: list[list[float]]) -> list[tuple[int, int]]:
    """Appariement glouton de poids maximal (repli sans SciPy)."""
    pairs: list[tuple[float, int, int]] = []
    for i, row in enumerate(similarities):
        for j, value in enumerate(row):
            if value > 0:
                pairs.append((value, i, j))
    pairs.sort(reverse=True)
    used_i: set[int] = set()
    used_j: set[int] = set()
    chosen: list[tuple[int, int]] = []
    for value, i, j in pairs:
        if i in used_i or j in used_j:
            continue
        used_i.add(i)
        used_j.add(j)
        chosen.append((i, j))
    return chosen


def _affectation_optimale(similarities: list[list[float]]) -> list[tuple[int, int]]:
    """Appariement optimal (hongrois) si SciPy est disponible, sinon glouton."""
    if not similarities:
        return []
    try:
        import numpy as np
        from scipy.optimize import linear_sum_assignment

        matrix = np.asarray(similarities, dtype=float)
        rows, cols = linear_sum_assignment(-matrix)
        return [
            (int(i), int(j))
            for i, j in zip(rows, cols)
            if matrix[i, j] > 0
        ]
    except Exception:
        return _affectation_gloutonne(similarities)


def _correspondances_fonctions(
    ref: str,
    cand: str,
    ref_tokens: Sequence[Token],
    cand_tokens: Sequence[Token],
    language_ref: str | None,
    language_cand: str | None,
) -> tuple[float | None, list[Match], dict[str, Any]]:
    """Apparie les fonctions détectées et calcule leur couverture."""
    try:
        from .level3_structure import extraire_fonctions
    except Exception:  # pragma: no cover
        return None, [], {"available": False}

    ref_functions = [
        fn for fn in extraire_fonctions(ref, language_ref) if fn.name.lower() != "main"
    ]
    cand_functions = [
        fn for fn in extraire_fonctions(cand, language_cand) if fn.name.lower() != "main"
    ]
    if not ref_functions or not cand_functions:
        return None, [], {
            "available": False,
            "ref_functions": len(ref_functions),
            "cand_functions": len(cand_functions),
        }

    def function_tokens(tokens: Sequence[Token], start: int, end: int) -> list[str]:
        return [token.value for token in tokens if start <= token.line <= end]

    ref_streams = [
        function_tokens(ref_tokens, fn.start_line, fn.end_line) for fn in ref_functions
    ]
    cand_streams = [
        function_tokens(cand_tokens, fn.start_line, fn.end_line)
        for fn in cand_functions
    ]
    similarities = [
        [indice_jaccard_multiensembles(a, b) for b in cand_streams] for a in ref_streams
    ]
    pairs = _affectation_optimale(similarities)

    total_weight = sum(max(1, len(stream)) for stream in ref_streams) + sum(
        max(1, len(stream)) for stream in cand_streams
    )
    matched_weight = 0.0
    weighted_similarity = 0.0
    matches: list[Match] = []
    for i, j in pairs:
        similarity = similarities[i][j]
        weight = min(max(1, len(ref_streams[i])), max(1, len(cand_streams[j])))
        matched_weight += weight
        weighted_similarity += similarity * weight
        ref_fn, cand_fn = ref_functions[i], cand_functions[j]
        matches.append(
            Match(
                ref_start=ref_fn.start_line,
                ref_end=ref_fn.end_line,
                cand_start=cand_fn.start_line,
                cand_end=cand_fn.end_line,
                similarity=similarity,
                tokens=weight,
                label=f"fonction {ref_fn.name} ↔ {cand_fn.name}",
            )
        )

    # Similarité moyenne des paires × couverture des fonctions. Pour deux
    # fichiers identiques, les deux facteurs valent 1.
    function_score = (
        2.0 * weighted_similarity / total_weight if total_weight else 0.0
    )
    return function_score, matches, {
        "available": True,
        "ref_functions": len(ref_functions),
        "cand_functions": len(cand_functions),
        "matched_functions": len(pairs),
        "matched_weight": matched_weight,
        "total_weight": total_weight,
        "assignment": "hungarian" if _scipy_est_disponible() else "greedy",
        "pairs": [
            {
                "ref": ref_functions[i].name,
                "cand": cand_functions[j].name,
                "similarity": round(similarities[i][j], 6),
                "ref_lines": [ref_functions[i].start_line, ref_functions[i].end_line],
                "cand_lines": [cand_functions[j].start_line, cand_functions[j].end_line],
            }
            for i, j in pairs
        ],
    }


def _scipy_est_disponible() -> bool:
    try:
        import scipy  # noqa: F401

        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Comparaison
# ---------------------------------------------------------------------------


def _valider_poids(weights: Mapping[str, float] | None) -> dict[str, float]:
    if weights is None:
        return dict(DEFAULT_WEIGHTS)
    unknown = set(weights) - set(DEFAULT_WEIGHTS)
    if unknown:
        raise ValueError(f"Poids inconnus : {sorted(unknown)}")
    chosen = {key: float(weights.get(key, 0.0)) for key in DEFAULT_WEIGHTS}
    if any(value < 0 for value in chosen.values()):
        raise ValueError("Les poids doivent être positifs ou nuls")
    if sum(chosen.values()) <= 0:
        raise ValueError("La somme des poids doit être strictement positive")
    return chosen


def compare(
    ref: str,
    cand: str,
    *,
    language: str | None = None,
    lang: str | None = None,
    language_ref: str | None = None,
    language_cand: str | None = None,
    k: int = 5,
    window: int = 4,
    min_tile: int | None = None,
    weights: Mapping[str, float] | None = None,
    use_functions: bool = True,
    max_cells: int = 25_000_000,
) -> Result:
    """Compare deux sources au niveau des tokens.

    Parameters
    ----------
    k:
        Taille des k-grammes (5 par défaut).
    window:
        Fenêtre Winnowing (4 par défaut).
    min_tile:
        Longueur minimale d'une tuile GST (``k`` par défaut).
    weights:
        Poids de ``gst``, ``winnowing`` et ``functions``.
    use_functions:
        Active l'appariement optionnel des fonctions.
    max_cells:
        Au-delà de ``|ref| × |cand|`` cellules, un repli difflib est utilisé.
    """
    if k <= 0:
        raise ValueError("k doit être supérieur à 0")
    if window <= 0:
        raise ValueError("window doit être supérieur à 0")
    effective_language = language or lang or language_ref or language_cand
    ref_lang = language_ref or effective_language or detect_language(None, ref)
    cand_lang = language_cand or effective_language or detect_language(None, cand)

    ref_tokens = decouper_en_jetons(ref, ref_lang)
    cand_tokens = decouper_en_jetons(cand, cand_lang)

    if not ref_tokens and not cand_tokens:
        return Result(
            score=1.0,
            matches=[],
            details={
                "level": 2,
                "k": k,
                "window": window,
                "ref_tokens": 0,
                "cand_tokens": 0,
                "note": "deux fichiers vides",
            },
        )
    if not ref_tokens or not cand_tokens:
        return Result(
            score=0.0,
            matches=[],
            details={
                "level": 2,
                "k": k,
                "window": window,
                "ref_tokens": len(ref_tokens),
                "cand_tokens": len(cand_tokens),
                "note": "un fichier est vide",
            },
        )

    ref_values = valeurs_normalisees(ref_tokens)
    cand_values = valeurs_normalisees(cand_tokens)

    # --- Winnowing ---------------------------------------------------------
    ref_grams = hachages_k_grammes(ref_values, k)
    cand_grams = hachages_k_grammes(cand_values, k)
    ref_fingerprints = selectionner_empreintes_winnowing([g.value for g in ref_grams], window)
    cand_fingerprints = selectionner_empreintes_winnowing([g.value for g in cand_grams], window)
    if ref_fingerprints or cand_fingerprints:
        winnowing_score = indice_jaccard_ensembles(ref_fingerprints, cand_fingerprints)
    else:
        # Fichiers plus courts que k : comparaison des multi-ensembles.
        winnowing_score = indice_jaccard_multiensembles(ref_values, cand_values)

    # --- GST ---------------------------------------------------------------
    effective_min_tile = max(1, int(min_tile if min_tile is not None else k))
    fallback = len(ref_values) * len(cand_values) > max_cells
    if fallback:
        effective_min_tile = max(1, min(effective_min_tile, min(len(ref_values), len(cand_values))))
        tiles = _repli_pavage_glouton(ref_values, cand_values, effective_min_tile)
    else:
        tiles = pavage_glouton_jetons(ref_values, cand_values, effective_min_tile)
    coverage = couverture_pavage(tiles, len(ref_values), len(cand_values))

    # --- Fragments remappés sur les lignes --------------------------------
    tile_matches: list[Match] = []
    for tile in tiles:
        ref_lines = [t.line for t in ref_tokens[tile.ref_start : tile.ref_start + tile.length]]
        cand_lines = [t.line for t in cand_tokens[tile.cand_start : tile.cand_start + tile.length]]
        if not ref_lines or not cand_lines:
            continue
        tile_matches.append(
            Match(
                ref_start=min(ref_lines),
                ref_end=max(ref_lines),
                cand_start=min(cand_lines),
                cand_end=max(cand_lines),
                similarity=1.0,
                tokens=tile.length,
                label="tuile GST",
            )
        )

    # --- Fonctions (optionnel) --------------------------------------------
    function_score: float | None = None
    function_matches: list[Match] = []
    function_details: dict[str, Any] = {"available": False}
    chosen_weights = _valider_poids(weights)
    if use_functions:
        function_score, function_matches, function_details = _correspondances_fonctions(
            ref,
            cand,
            ref_tokens,
            cand_tokens,
            ref_lang,
            cand_lang,
        )

    if function_score is None:
        if weights is None:
            score = weighted_average(
                (
                    (coverage, DEFAULT_WEIGHTS_NO_FUNCTIONS["gst"]),
                    (winnowing_score, DEFAULT_WEIGHTS_NO_FUNCTIONS["winnowing"]),
                )
            )
            weights_used = dict(DEFAULT_WEIGHTS_NO_FUNCTIONS)
        else:
            # Poids personnalisés : on conserve gst/winnowing et on ignore
            # simplement le poids des fonctions, indisponibles.
            score = weighted_average(
                (
                    (coverage, chosen_weights["gst"]),
                    (winnowing_score, chosen_weights["winnowing"]),
                )
            )
            weights_used = chosen_weights
    else:
        score = weighted_average(
            (
                (coverage, chosen_weights["gst"]),
                (winnowing_score, chosen_weights["winnowing"]),
                (function_score, chosen_weights["functions"]),
            )
        )
        weights_used = chosen_weights

    matches = merge_matches(tile_matches + function_matches)
    return Result(
        score=score,
        matches=matches,
        details={
            "level": 2,
            "metrics": {
                "couverture_pavage": round(coverage, 6),
                "winnowing_jaccard": round(winnowing_score, 6),
                "functions": (
                    round(function_score, 6) if function_score is not None else None
                ),
            },
            "weights": weights_used,
            "k": k,
            "window": window,
            "min_tile": effective_min_tile,
            "ref_tokens": len(ref_values),
            "cand_tokens": len(cand_values),
            "tiles": len(tiles),
            "matched_tokens": sum(tile.length for tile in tiles),
            "gst_mode": "difflib-fallback" if fallback else "gst",
            "functions": function_details,
            "languages": {"ref": ref_lang, "cand": cand_lang},
        },
    )


__all__ = [
    "DEFAULT_WEIGHTS",
    "KGram",
    "Tile",
    "Token",
    "compare",
    "pavage_glouton_jetons",
    "couverture_pavage",
    "indice_jaccard_ensembles",
    "hachages_k_grammes",
    "indice_jaccard_multiensembles",
    "valeurs_normalisees",
    "decouper_en_jetons",
    "selectionner_empreintes_winnowing",
]
