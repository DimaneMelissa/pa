"""Niveau 3 — similarité structurelle multi-langages.

Le source est parsé avec tree-sitter puis converti en un arbre abstrait dont
les nœuds appartiennent à un vocabulaire commun : ``FUNCTION_DEF``, ``LOOP``,
``CONDITIONAL``, ``ASSIGN``, ``VAR_DECL``, ``CALL``, ``RETURN``,
``BINARY_OP``, ``COMPARE``, ``INDEX``, ``BLOCK``, etc.

Quatre signaux sont combinés :

1. séquence des catégories en parcours préfixe (n-grammes + GST) ;
2. profil de contrôle de flux (fréquences, imbrication, appels, récursion),
   comparé par similarité cosinus et distance de variation totale ;
3. signatures des fonctions (paramètres, boucles, conditions, récursion,
   appels, accès indexés), appariées globalement ;
4. sous-arbres de contrôle hachés (type Merkle) comparés en multi-ensemble.

Si les deux fichiers sont dans le même langage, le score est combiné avec
celui du niveau 2 (tokens) selon un poids configurable.

Un repli par tokens (sans tree-sitter) reste disponible, avec les limites
documentées dans ``docs/methodology.md``.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

from .languages import (
    canonical_language,
    detect_language,
    get_tree_sitter_language,
    tree_sitter_available,
)
from .models import Match, Result, clamp01, merge_matches, weighted_average
from .preprocess import normalize_newlines

DEFAULT_WEIGHTS: dict[str, float] = {
    "sequence": 0.35,
    "profile": 0.20,
    "functions": 0.25,
    "merkle": 0.20,
}
DEFAULT_SAME_LANGUAGE_WEIGHT = 0.50

CATEGORIES: tuple[str, ...] = (
    "FUNCTION_DEF",
    "PARAM",
    "LOOP",
    "CONDITIONAL",
    "ASSIGN",
    "VAR_DECL",
    "CALL",
    "RETURN",
    "BINARY_OP",
    "COMPARE",
    "INDEX",
    "BLOCK",
    "JUMP",
    "THROW",
)

_CATEGORY_INDEX = {category: index for index, category in enumerate(CATEGORIES)}


def categorie_canonique(category: str) -> str:
    """Catégorie utilisée pour *comparer* les structures.

    Une déclaration avec initialisation (``int x = 0`` en Java/C/JS) et une
    affectation Python (``x = 0``) jouent le même rôle algorithmique. Les
    fusionner évite un biais purement syntaxique entre langages. Les compteurs
    détaillés conservent néanmoins ``VAR_DECL`` et ``ASSIGN`` séparément.
    """
    return "ASSIGN" if category in {"ASSIGN", "VAR_DECL"} else category

_NODE_CATEGORIES: dict[str, str] = {
    # Fonctions / méthodes
    "function_definition": "FUNCTION_DEF",
    "method_declaration": "FUNCTION_DEF",
    "constructor_declaration": "FUNCTION_DEF",
    "function_declaration": "FUNCTION_DEF",
    "function_expression": "FUNCTION_DEF",
    "function_item": "FUNCTION_DEF",
    "generator_function": "FUNCTION_DEF",
    "generator_function_declaration": "FUNCTION_DEF",
    "arrow_function": "FUNCTION_DEF",
    "method_definition": "FUNCTION_DEF",
    "local_function_statement": "FUNCTION_DEF",
    # Boucles
    "for_statement": "LOOP",
    "for_in_statement": "LOOP",
    "for_expression": "LOOP",
    "while_statement": "LOOP",
    "while_expression": "LOOP",
    "do_statement": "LOOP",
    "loop_expression": "LOOP",
    "enhanced_for_statement": "LOOP",
    "range_based_for_statement": "LOOP",
    "foreach_statement": "LOOP",
    # Conditions
    "if_statement": "CONDITIONAL",
    "elif_clause": "CONDITIONAL",
    "switch_statement": "CONDITIONAL",
    "switch_expression": "CONDITIONAL",
    "conditional_expression": "CONDITIONAL",
    "ternary_expression": "CONDITIONAL",
    "match_statement": "CONDITIONAL",
    "catch_clause": "CONDITIONAL",
    # Affectations et déclarations
    "assignment": "ASSIGN",
    "assignment_expression": "ASSIGN",
    "augmented_assignment": "ASSIGN",
    "augmented_assignment_expression": "ASSIGN",
    "update_expression": "ASSIGN",
    "declaration": "VAR_DECL",
    "local_variable_declaration": "VAR_DECL",
    "lexical_declaration": "VAR_DECL",
    "variable_declaration": "VAR_DECL",
    # Appels
    "call": "CALL",
    "call_expression": "CALL",
    "method_invocation": "CALL",
    "function_call": "CALL",
    "object_creation_expression": "CALL",
    "new_expression": "CALL",
    "array_creation_expression": "CALL",
    # Retour / sauts / exceptions
    "return_statement": "RETURN",
    "break_statement": "JUMP",
    "continue_statement": "JUMP",
    "yield_statement": "RETURN",
    "raise_statement": "THROW",
    "throw_statement": "THROW",
    # Opérateurs
    "binary_operator": "BINARY_OP",
    "binary_expression": "BINARY_OP",
    "boolean_operator": "BINARY_OP",
    "comparison_operator": "COMPARE",
    "instanceof_expression": "COMPARE",
    # Accès indexés
    "subscript": "INDEX",
    "subscript_expression": "INDEX",
    "array_access": "INDEX",
    "element_access_expression": "INDEX",
    "index_expression": "INDEX",
    # Blocs
    "block": "BLOCK",
    "compound_statement": "BLOCK",
    "statement_block": "BLOCK",
    # Paramètres (un seul nœud par fonction)
    "parameters": "PARAM",
    "formal_parameters": "PARAM",
    "parameter_list": "PARAM",
}

# Wrappers syntaxiques explicitement ignorés (leurs enfants sont conservés).
_TRANSPARENT_TYPES: set[str] = {
    "program",
    "module",
    "translation_unit",
    "class_body",
    "interface_body",
    "enum_body",
    "enum_body_declarations",
    "declaration_list",
    "expression_statement",
    "parenthesized_expression",
    "variable_declarator",
    "init_declarator",
    "field_declaration",
    "field_definition",
    "public_field_definition",
    "property_declaration",
    "formal_parameter",
    "parameter_declaration",
    "typed_parameter",
    "default_parameter",
    "typed_default_parameter",
    "spread_parameter",
    "rest_pattern",
    "else_clause",
    "finally_clause",
    "switch_block",
    "switch_block_statement_group",
    "switch_label",
    "case_statement",
    "labeled_statement",
    "type_cast_expression",
    "cast_expression",
    "sizeof_expression",
    "preproc_include",
    "preproc_def",
    "preproc_ifdef",
    "import_statement",
    "import_from_statement",
    "import_declaration",
    "package_declaration",
    "package_clause",
    "using_declaration",
    "namespace_definition",
    "class_declaration",
    "interface_declaration",
    "enum_declaration",
    "record_declaration",
    "annotation",
    "modifiers",
    "type_parameters",
    "type_parameter",
    "type_arguments",
    "type_argument",
    "type_annotation",
    "generic_type",
    "array_type",
    "integral_type",
    "floating_point_type",
    "primitive_type",
    "void_type",
    "dimensions",
    "comment",
}

_COMPARISON_TOKENS: set[str] = {
    "<",
    ">",
    "<=",
    ">=",
    "==",
    "!=",
    "===",
    "!==",
    "is",
    "is not",
    "in",
    "not in",
    "instanceof",
}

_FOR_TYPES: set[str] = {
    "for_statement",
    "for_in_statement",
    "for_expression",
    "enhanced_for_statement",
    "range_based_for_statement",
    "foreach_statement",
}

_CALL_TYPES: set[str] = {
    "call",
    "call_expression",
    "method_invocation",
    "function_call",
    "object_creation_expression",
    "new_expression",
}

_IDENTIFIER_TYPES: set[str] = {
    "identifier",
    "field_identifier",
    "property_identifier",
    "type_identifier",
    "operator_name",
    "destructor_name",
}

_KEYWORD_TO_CATEGORY: dict[str, str] = {
    "for": "LOOP",
    "while": "LOOP",
    "do": "LOOP",
    "if": "CONDITIONAL",
    "elif": "CONDITIONAL",
    "else": "CONDITIONAL",
    "switch": "CONDITIONAL",
    "case": "CONDITIONAL",
    "return": "RETURN",
    "break": "JUMP",
    "continue": "JUMP",
    "throw": "THROW",
    "raise": "THROW",
    "int": "VAR_DECL",
    "long": "VAR_DECL",
    "float": "VAR_DECL",
    "double": "VAR_DECL",
    "char": "VAR_DECL",
    "var": "VAR_DECL",
    "let": "VAR_DECL",
    "const": "VAR_DECL",
    "def": "FUNCTION_DEF",
    "function": "FUNCTION_DEF",
    "class": None,  # type: ignore[dict-item]
}


@dataclass
class AbsNode:
    """Nœud de l'AST abstrait, avec ses lignes source d'origine."""

    category: str
    start_line: int
    end_line: int
    children: list["AbsNode"] = field(default_factory=list)
    name: str = ""
    params: int = 0
    source_type: str = ""

    def walk(self) -> Iterable["AbsNode"]:
        yield self
        for child in self.children:
            yield from child.walk()

    def size(self) -> int:
        return 1 + sum(child.size() for child in self.children)


@dataclass(frozen=True)
class FunctionInfo:
    """Fonction détectée dans le fichier (indépendante du langage)."""

    name: str
    start_line: int
    end_line: int
    params: int = 0
    body_start_line: int = 0
    body_end_line: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "params": self.params,
        }


# ---------------------------------------------------------------------------
# Parsing et conversion en AST abstrait
# ---------------------------------------------------------------------------


def _texte_noeud(node: Any) -> str:
    try:
        return node.text.decode("utf-8", errors="replace")
    except Exception:
        return ""


def _enfant_champ(node: Any, *names: str) -> Any | None:
    for name in names:
        try:
            child = node.child_by_field_name(name)
        except Exception:
            child = None
        if child is not None:
            return child
    return None


def _operateur_noeud(node: Any) -> str:
    """Retourne l'opérateur d'un nœud binaire (enfant anonyme)."""
    for child in getattr(node, "children", []):
        child_type = getattr(child, "type", "")
        if child_type in _COMPARISON_TOKENS:
            return child_type
    text = _texte_noeud(node).strip()
    for operator in sorted(_COMPARISON_TOKENS, key=len, reverse=True):
        if operator in text:
            return operator
    return ""


def _categorie_pour(node: Any) -> str | None:
    node_type = node.type
    if node_type in _NODE_CATEGORIES:
        category = _NODE_CATEGORIES[node_type]
        if category in {"BINARY_OP", "COMPARE"} and node_type in {
            "binary_expression",
            "binary_operator",
        }:
            if _operateur_noeud(node) in _COMPARISON_TOKENS:
                return "COMPARE"
        return category
    return None


def _nombre_parametres(node: Any) -> int:
    params_node = _enfant_champ(node, "parameters", "parameter_list")
    if params_node is None:
        for descendant in _parcourir_noeuds(node):
            if descendant.type in {"parameters", "formal_parameters", "parameter_list"}:
                params_node = descendant
                break
    if params_node is None:
        return 0
    ignored = {
        "(",
        ")",
        ",",
        "comment",
        "modifiers",
        "annotation",
        "type_identifier",
        "primitive_type",
        "integral_type",
        "floating_point_type",
        "array_type",
        "void_type",
        "dimensions",
        "type_parameter",
    }
    candidates = [
        child
        for child in getattr(params_node, "children", [])
        if child.is_named and child.type not in ignored
    ]
    if len(candidates) == 1 and _texte_noeud(candidates[0]).strip() == "void":
        return 0
    count = 0
    for candidate in candidates:
        text = _texte_noeud(candidate).strip()
        if text in {"self", "cls", "this"}:
            continue
        if candidate.type in _IDENTIFIER_TYPES and text in {"self", "cls", "this"}:
            continue
        count += 1
    return count


def _parcourir_noeuds(node: Any) -> Iterable[Any]:
    yield node
    for child in getattr(node, "children", []):
        yield from _parcourir_noeuds(child)


def _nom_fonction(node: Any) -> str:
    name_node = _enfant_champ(node, "name")
    if name_node is not None:
        return _texte_noeud(name_node)
    declarator = _enfant_champ(node, "declarator")
    if declarator is not None:
        for descendant in _parcourir_noeuds(declarator):
            if descendant.type in _IDENTIFIER_TYPES:
                return _texte_noeud(descendant)
    for descendant in _parcourir_noeuds(node):
        if descendant.type in _IDENTIFIER_TYPES:
            return _texte_noeud(descendant)
    return "<anonyme>"


def _nom_appel(node: Any) -> str:
    target = _enfant_champ(node, "function", "name")
    if target is None:
        return ""
    text = _texte_noeud(target).strip()
    if not text:
        return ""
    # Méthode / attribut : on garde le dernier segment.
    return re.split(r"[.:>\-]", text)[-1] or text


def _convertir_noeud(node: Any) -> list[AbsNode]:
    node_type = node.type
    category = _categorie_pour(node)

    # Les boucles ne conservent que leur corps : les en-têtes (initialisation,
    # condition, incrément, itérable) sont très dépendants du langage.
    if category == "LOOP":
        body = _enfant_champ(node, "body")
        children: list[AbsNode] = []
        if body is not None:
            for child in _convertir_noeud(body):
                children.append(child)
        else:
            for child_node in getattr(node, "children", []):
                children.extend(_convertir_noeud(child_node))
    else:
        children = []
        for index, child_node in enumerate(getattr(node, "children", [])):
            # On ignore les en-têtes des boucles C/Java/JS même si le champ
            # « body » n'est pas exposé par la grammaire.
            if node_type in _FOR_TYPES:
                try:
                    field_name = node.field_name_for_child(index)
                except Exception:
                    field_name = None
                if field_name in {"init", "initializer", "update", "increment"}:
                    continue
            children.extend(_convertir_noeud(child_node))

    if category is None:
        # Nœud transparent : on remonte ses enfants (s'il est ignoré), sinon
        # on ignore complètement le sous-arbre (identifiants, littéraux...).
        if node_type in _TRANSPARENT_TYPES or node.is_named:
            if node_type in _IDENTIFIER_TYPES or node_type in {
                "string",
                "string_literal",
                "number",
                "integer",
                "decimal_integer_literal",
                "number_literal",
                "comment",
                "true",
                "false",
                "null",
                "none",
                "this",
                "super",
            }:
                return []
            return children
        return []

    start_line = node.start_point[0] + 1
    end_line = node.end_point[0] + 1
    name = ""
    params = 0
    if category == "FUNCTION_DEF":
        name = _nom_fonction(node)
        # Les points d'entrée sont du code de pilotage, pas l'algorithme.
        if name.lower() in {"main", "main_"}:  # « main » est ignoré
            return []
        params = _nombre_parametres(node)
    elif category == "CALL":
        name = _nom_appel(node)
    return [
        AbsNode(
            category=category,
            start_line=start_line,
            end_line=end_line,
            children=children,
            name=name,
            params=params,
            source_type=node_type,
        )
    ]


def _analyser_tree_sitter(text: str, language: str | None) -> Any | None:
    canonical = canonical_language(language)
    if canonical is None:
        return None
    ts_language = get_tree_sitter_language(canonical)
    if ts_language is None:
        return None
    try:
        from tree_sitter import Parser

        try:
            parser = Parser(ts_language)
        except TypeError:  # anciennes versions de tree-sitter
            parser = Parser()
            parser.set_language(ts_language)
        return parser.parse(text.encode("utf-8", errors="replace"))
    except Exception:
        return None


def _arbre_abstrait_repli(text: str, language: str | None) -> AbsNode:
    """Repli sans tree-sitter : catégories déduites des tokens.

    La structure arborescente n'est pas reconstruite ; seuls les signaux de
    surface (mots-clés, opérateurs, appels) sont disponibles. Les signatures
    de fonctions et les hachages Merkle sont alors désactivés.
    """
    from .level2_tokens import decouper_en_jetons

    tokens = decouper_en_jetons(text, language)
    line_count = max(1, text.count("\n") + 1)
    children: list[AbsNode] = []
    for index, token in enumerate(tokens):
        category: str | None = None
        if token.kind == "KEYWORD" and token.value in _KEYWORD_TO_CATEGORY:
            category = _KEYWORD_TO_CATEGORY[token.value]
        elif token.kind == "OP":
            if token.value in _COMPARISON_TOKENS:
                category = "COMPARE"
            elif token.value in {"=", "+=", "-=", "*=", "/=", "++", "--"}:
                category = "ASSIGN"
            elif token.value in _COMPARISON_TOKENS or token.value in {"+", "-", "*", "/", "%"}:
                category = "BINARY_OP"
        elif token.kind == "ID":
            if index + 1 < len(tokens) and tokens[index + 1].value == "(":
                category = "CALL"
        if category:
            children.append(
                AbsNode(
                    category=category,
                    start_line=token.line,
                    end_line=token.line,
                    source_type="token",
                )
            )
    return AbsNode("ROOT", 1, line_count, children=children)


def arbre_abstrait(
    text: str, language: str | None = None
) -> tuple[AbsNode, str | None, bool]:
    """Construit l'AST abstrait d'un source.

    Returns
    -------
    (root, language, fallback)
        ``fallback`` vaut ``True`` si tree-sitter n'était pas disponible.
    """
    text = normalize_newlines(text)
    resolved_language = canonical_language(language) or detect_language(None, text)
    tree = _analyser_tree_sitter(text, resolved_language)
    line_count = max(1, text.count("\n") + 1)
    if tree is None:
        return (
            _arbre_abstrait_repli(text, resolved_language),
            resolved_language,
            True,
        )
    children: list[AbsNode] = []
    for child in tree.root_node.children:
        children.extend(_convertir_noeud(child))
    return (
        AbsNode(
            "ROOT",
            1,
            line_count,
            children=children,
            source_type="root",
        ),
        resolved_language,
        False,
    )


# ---------------------------------------------------------------------------
# Extraction de fonctions (utilisée aussi par le niveau 2)
# ---------------------------------------------------------------------------


def _collecter_infos_fonctions(node: Any, output: list[FunctionInfo]) -> None:
    if node.type in {
        "function_definition",
        "method_declaration",
        "constructor_declaration",
        "function_declaration",
        "function_expression",
        "function_item",
        "generator_function",
        "generator_function_declaration",
        "arrow_function",
        "method_definition",
        "local_function_statement",
    }:
        start = node.start_point[0] + 1
        end = node.end_point[0] + 1
        body = _enfant_champ(node, "body")
        body_start = body.start_point[0] + 1 if body is not None else start
        body_end = body.end_point[0] + 1 if body is not None else end
        output.append(
            FunctionInfo(
                name=_nom_fonction(node),
                start_line=start,
                end_line=end,
                params=_nombre_parametres(node),
                body_start_line=body_start,
                body_end_line=body_end,
            )
        )
    for child in getattr(node, "children", []):
        _collecter_infos_fonctions(child, output)


def _extraire_fonctions_repli(text: str, language: str | None) -> list[FunctionInfo]:
    canonical = canonical_language(language)
    text = normalize_newlines(text)
    lines = text.split("\n")
    functions: list[FunctionInfo] = []
    if canonical == "python":
        pattern = re.compile(r"^(?P<indent>[ \t]*)def\s+(?P<name>\w+)\s*\((?P<params>[^)]*)\)")
        for index, line in enumerate(lines):
            match = pattern.match(line)
            if not match:
                continue
            indent = len(match.group("indent").expandtabs(4))
            end = index
            for probe in range(index + 1, len(lines)):
                content = lines[probe]
                if not content.strip():
                    continue
                current_indent = len(content) - len(content.lstrip(" \t"))
                current_indent = len(content[:current_indent].expandtabs(4))
                if current_indent <= indent and not content.lstrip().startswith(("#", "@")):
                    break
                end = probe
            params = _compter_parametres_texte(match.group("params"))
            functions.append(
                FunctionInfo(
                    name=match.group("name"),
                    start_line=index + 1,
                    end_line=end + 1,
                    params=params,
                    body_start_line=index + 1,
                    body_end_line=end + 1,
                )
            )
        return functions

    # C-like : repérage d'un en-tête puis équilibrage des accolades.
    header = re.compile(
        r"(?m)^[ \t]*(?:(?:public|private|protected|static|final|synchronized|"
        r"abstract|native|inline|const|constexpr|virtual|override|async)\s+)*"
        r"[A-Za-z_][\w:<>,\[\]\s\*&]*?\s+(?P<name>[A-Za-z_]\w*)\s*"
        r"\((?P<params>[^;{}()]*)\)\s*\{"
    )
    excluded = {"if", "for", "while", "switch", "catch", "do", "else"}
    for match in header.finditer(text):
        name = match.group("name")
        if name in excluded:
            continue
        brace = text.find("{", match.start())
        depth = 0
        end_offset = len(text)
        for position in range(brace, len(text)):
            char = text[position]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    end_offset = position
                    break
        start_line = text.count("\n", 0, match.start()) + 1
        end_line = text.count("\n", 0, end_offset) + 1
        functions.append(
            FunctionInfo(
                name=name,
                start_line=start_line,
                end_line=end_line,
                params=_compter_parametres_texte(match.group("params")),
                body_start_line=start_line,
                body_end_line=end_line,
            )
        )
    return functions


def _compter_parametres_texte(params: str) -> int:
    params = params.strip()
    if not params or params == "void":
        return 0
    # Supprime les valeurs par défaut et les génériques pour compter les virgules.
    depth = 0
    count = 1
    for char in params:
        if char in "<([":
            depth += 1
        elif char in ">)]":
            depth = max(0, depth - 1)
        elif char == "," and depth == 0:
            count += 1
    return count


def extraire_fonctions(text: str, language: str | None = None) -> list[FunctionInfo]:
    """Extrait les fonctions/méthodes avec leurs lignes source.

    Utilise tree-sitter si disponible, sinon un repli par expressions
    régulières (Python et langages à accolades).
    """
    resolved = canonical_language(language) or detect_language(None, text)
    tree = _analyser_tree_sitter(text, resolved)
    if tree is None:
        return _extraire_fonctions_repli(text, resolved)
    functions: list[FunctionInfo] = []
    _collecter_infos_fonctions(tree.root_node, functions)
    functions.sort(key=lambda fn: (fn.start_line, fn.end_line))
    return functions


# ---------------------------------------------------------------------------
# Signaux structurels
# ---------------------------------------------------------------------------


def categories_prefixees(root: AbsNode) -> list[str]:
    """Séquence des catégories en parcours préfixe (racine exclue).

    Les catégories sont canonisées (``VAR_DECL`` → ``ASSIGN``) pour la
    comparaison inter-langages.
    """
    return [
        categorie_canonique(node.category) for node in root.walk() if node is not root
    ]


def _jaccard_ngrammes(sequence: Sequence[str], n: int) -> Counter[tuple[str, ...]]:
    if len(sequence) < n:
        return Counter()
    return Counter(tuple(sequence[i : i + n]) for i in range(len(sequence) - n + 1))


def _jaccard_compteurs(a: Counter[Any], b: Counter[Any]) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    intersection = sum((a & b).values())
    union = sum((a | b).values())
    return intersection / union if union else 1.0


def _hachage_sous_arbre(node: AbsNode, depth: int = 0, max_depth: int = 2) -> int:
    digest = hashlib.blake2b(digest_size=8)
    digest.update(categorie_canonique(node.category).encode("ascii", errors="ignore"))
    if depth < max_depth:
        for child in node.children:
            digest.update(_hachage_sous_arbre(child, depth + 1, max_depth).to_bytes(8, "little"))
    return int.from_bytes(digest.digest(), "little")


def empreintes_merkle(root: AbsNode) -> Counter[int]:
    """Multi-ensemble de hachages de sous-arbres de contrôle (Merkle).

    Seuls les sous-arbres enracinés sur ``FUNCTION_DEF``, ``LOOP`` ou
    ``CONDITIONAL`` sont retenus : ils portent la structure algorithmique et
    évitent que des suites génériques de déclarations ne gonflent le score.
    """
    fingerprints: Counter[int] = Counter()
    for node in root.walk():
        if node.category in {"FUNCTION_DEF", "LOOP", "CONDITIONAL"} and node.size() >= 2:
            fingerprints[_hachage_sous_arbre(node)] += 1
    return fingerprints


@dataclass
class StructureProfile:
    counts: dict[str, int]
    total_nodes: int
    max_loop_depth: int
    max_conditional_depth: int
    function_count: int
    recursion_count: int
    index_count: int
    call_count: int
    loop_count: int
    conditional_count: int
    params_total: int
    vector: list[float]
    metadata: dict[str, Any] = field(default_factory=dict)


def _parcourir_profondeurs(
    root: AbsNode,
    *,
    loop_depth: int = 0,
    conditional_depth: int = 0,
) -> tuple[int, int]:
    max_loop = loop_depth
    max_cond = conditional_depth
    for child in root.children:
        child_loop = loop_depth + (child.category == "LOOP")
        child_cond = conditional_depth + (child.category == "CONDITIONAL")
        max_loop = max(max_loop, child_loop)
        max_cond = max(max_cond, child_cond)
        sub_loop, sub_cond = _parcourir_profondeurs(
            child,
            loop_depth=child_loop,
            conditional_depth=child_cond,
        )
        max_loop = max(max_loop, sub_loop)
        max_cond = max(max_cond, sub_cond)
    return max_loop, max_cond


def _noeuds_fonctions(root: AbsNode) -> list[AbsNode]:
    return [node for node in root.walk() if node.category == "FUNCTION_DEF"]


def construire_profil(root: AbsNode) -> StructureProfile:
    """Construit le profil de contrôle de flux et son vecteur de features."""
    counts: Counter[str] = Counter()
    for node in root.walk():
        if node is not root:
            counts[node.category] += 1
    total = sum(counts.values())
    canonical_counts: Counter[str] = Counter()
    for category, count in counts.items():
        canonical_counts[categorie_canonique(category)] += count
    max_loop_depth, max_cond_depth = _parcourir_profondeurs(root)
    functions = _noeuds_fonctions(root)
    params_total = sum(node.params for node in functions)

    recursion_count = 0
    for function in functions:
        normalized_name = function.name.replace("_", "").lower()
        if not normalized_name:
            continue
        for descendant in function.walk():
            if (
                descendant.category == "CALL"
                and descendant.name.replace("_", "").lower() == normalized_name
            ):
                recursion_count += 1
                break

    frequencies = [
        canonical_counts.get(categorie_canonique(category), 0) / total
        if total
        else 0.0
        for category in CATEGORIES
    ]
    binding_frequency = (
        counts.get("ASSIGN", 0) + counts.get("VAR_DECL", 0)
    ) / total if total else 0.0
    loops = counts.get("LOOP", 0)
    calls = counts.get("CALL", 0)
    indexes = counts.get("INDEX", 0)

    extra_features = [
        binding_frequency,
        min(max_loop_depth, 6) / 6.0,
        min(max_cond_depth, 6) / 6.0,
        min(params_total / max(1, len(functions)), 8.0) / 8.0,
        min(math.log1p(len(functions)), 4.0) / 4.0,
        min(calls / max(1, loops), 10.0) / 10.0,
        min(indexes / max(1, loops), 10.0) / 10.0,
        min(recursion_count, 4) / 4.0,
    ]
    vector = frequencies + extra_features
    metadata = {
        "counts": dict(sorted(counts.items())),
        "max_loop_depth": max_loop_depth,
        "max_conditional_depth": max_cond_depth,
        "function_count": len(functions),
        "recursion_count": recursion_count,
        "params_total": params_total,
        "loop_count": loops,
        "conditional_count": counts.get("CONDITIONAL", 0),
        "call_count": calls,
        "index_count": indexes,
        "total_nodes": total,
    }
    return StructureProfile(
        counts=dict(counts),
        total_nodes=total,
        max_loop_depth=max_loop_depth,
        max_conditional_depth=max_cond_depth,
        function_count=len(functions),
        recursion_count=recursion_count,
        index_count=indexes,
        call_count=calls,
        loop_count=loops,
        conditional_count=counts.get("CONDITIONAL", 0),
        params_total=params_total,
        vector=vector,
        metadata=metadata,
    )


def similarite_cosinus(a: Sequence[float], b: Sequence[float]) -> float:
    """Similarité cosinus, 0 si l'un des vecteurs est nul."""
    if len(a) != len(b):
        raise ValueError("Les vecteurs doivent avoir la même dimension")
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 1.0 if norm_a == norm_b else 0.0
    return clamp01(dot / (norm_a * norm_b))


def similarite_variation_totale(a: Sequence[float], b: Sequence[float]) -> float:
    """Similarité dérivée de la distance de variation totale (TVD)."""
    if len(a) != len(b):
        raise ValueError("Les vecteurs doivent avoir la même dimension")
    if not a:
        return 1.0
    distance = 0.5 * sum(abs(x - y) for x, y in zip(a, b))
    return clamp01(1.0 - distance)


def similarite_profil(a: StructureProfile, b: StructureProfile) -> float:
    """Combinaison cosinus + TVD du profil de contrôle de flux."""
    cosine = similarite_cosinus(a.vector, b.vector)
    tvd = similarite_variation_totale(a.vector, b.vector)
    return clamp01(0.5 * cosine + 0.5 * tvd)


def similarite_sequence(categories_a: Sequence[str], categories_b: Sequence[str]) -> dict[str, float]:
    """N-grammes + GST sur la séquence de catégories abstraites."""
    from .level2_tokens import pavage_glouton_jetons, couverture_pavage

    if not categories_a and not categories_b:
        return {"score": 1.0, "ngram3": 1.0, "ngram4": 1.0, "gst": 1.0}
    if not categories_a or not categories_b:
        return {"score": 0.0, "ngram3": 0.0, "ngram4": 0.0, "gst": 0.0}

    ngram3 = _jaccard_compteurs(_jaccard_ngrammes(categories_a, 3), _jaccard_ngrammes(categories_b, 3))
    ngram4 = _jaccard_compteurs(_jaccard_ngrammes(categories_a, 4), _jaccard_ngrammes(categories_b, 4))
    min_tile = max(1, min(3, len(categories_a), len(categories_b)))
    tiles = pavage_glouton_jetons(categories_a, categories_b, min_tile)
    gst = couverture_pavage(tiles, len(categories_a), len(categories_b))
    score = 0.45 * gst + 0.30 * ngram3 + 0.25 * ngram4
    return {
        "score": clamp01(score),
        "ngram3": ngram3,
        "ngram4": ngram4,
        "gst": gst,
    }


@dataclass
class FunctionSignature:
    name: str
    node: AbsNode
    params: int
    size: int
    counts: dict[str, int]
    vector: list[float]
    categories: tuple[str, ...]
    recursion: bool

    def similar_to(self, other: "FunctionSignature") -> float:
        cosine = similarite_cosinus(self.vector, other.vector)
        multiset = _jaccard_compteurs(Counter(self.categories), Counter(other.categories))
        # La séquence interne discrimine deux fonctions qui partagent les mêmes
        # catégories mais dans un ordre algorithmique different.
        sequence = similarite_sequence(self.categories, other.categories)["score"]
        return clamp01(0.35 * cosine + 0.25 * multiset + 0.40 * sequence)


def _signature_fonction(node: AbsNode) -> FunctionSignature:
    descendants = [descendant for descendant in node.walk() if descendant is not node]
    counts = Counter(descendant.category for descendant in descendants)
    size = len(descendants) + 1
    normalized_name = node.name.replace("_", "").lower()
    recursion = any(
        descendant.category == "CALL"
        and descendant.name.replace("_", "").lower() == normalized_name
        for descendant in descendants
    )
    canonical_counts: Counter[str] = Counter()
    for category, count in counts.items():
        canonical_counts[categorie_canonique(category)] += count
    frequencies = [
        canonical_counts.get(categorie_canonique(category), 0)
        / max(1, len(descendants))
        for category in CATEGORIES
    ]
    booleans = [
        1.0 if counts.get("LOOP") else 0.0,
        1.0 if counts.get("CONDITIONAL") else 0.0,
        1.0 if counts.get("CALL") else 0.0,
        1.0 if counts.get("RETURN") else 0.0,
        1.0 if counts.get("INDEX") else 0.0,
        1.0 if recursion else 0.0,
    ]
    vector = frequencies + booleans + [
        min(node.params, 8) / 8.0,
        min(math.log1p(size), 6.0) / 6.0,
    ]
    return FunctionSignature(
        name=node.name,
        node=node,
        params=node.params,
        size=size,
        counts=dict(counts),
        vector=vector,
        categories=tuple(
            categorie_canonique(descendant.category) for descendant in descendants
        ),
        recursion=recursion,
    )


def _affectation_gloutonne(similarities: list[list[float]]) -> list[tuple[int, int]]:
    candidates: list[tuple[float, int, int]] = []
    for i, row in enumerate(similarities):
        for j, value in enumerate(row):
            if value > 0:
                candidates.append((value, i, j))
    candidates.sort(reverse=True)
    used_i: set[int] = set()
    used_j: set[int] = set()
    pairs: list[tuple[int, int]] = []
    for _, i, j in candidates:
        if i in used_i or j in used_j:
            continue
        used_i.add(i)
        used_j.add(j)
        pairs.append((i, j))
    return pairs


def _affectation_structure(similarities: list[list[float]]) -> tuple[list[tuple[int, int]], str]:
    if not similarities:
        return [], "none"
    try:
        import numpy as np
        from scipy.optimize import linear_sum_assignment

        matrix = np.asarray(similarities, dtype=float)
        rows, cols = linear_sum_assignment(-matrix)
        return [(int(i), int(j)) for i, j in zip(rows, cols) if matrix[i, j] > 0], "hungarian"
    except Exception:
        return _affectation_gloutonne(similarities), "greedy"


def similarite_fonctions(
    root_a: AbsNode, root_b: AbsNode
) -> tuple[float | None, list[Match], dict[str, Any]]:
    """Appariement global des fonctions et score de signatures."""
    functions_a = [_signature_fonction(node) for node in _noeuds_fonctions(root_a)]
    functions_b = [_signature_fonction(node) for node in _noeuds_fonctions(root_b)]
    if not functions_a or not functions_b:
        return None, [], {
            "available": False,
            "ref_functions": len(functions_a),
            "cand_functions": len(functions_b),
        }

    similarities = [
        [signature_a.similar_to(signature_b) for signature_b in functions_b]
        for signature_a in functions_a
    ]
    pairs, method = _affectation_structure(similarities)

    total_weight = sum(signature.size for signature in functions_a) + sum(
        signature.size for signature in functions_b
    )
    matched_similarity = 0.0
    matches: list[Match] = []
    for i, j in pairs:
        similarity = similarities[i][j]
        weight = min(functions_a[i].size, functions_b[j].size)
        matched_similarity += similarity * weight
        signature_a, signature_b = functions_a[i], functions_b[j]
        matches.append(
            Match(
                ref_start=signature_a.node.start_line,
                ref_end=signature_a.node.end_line,
                cand_start=signature_b.node.start_line,
                cand_end=signature_b.node.end_line,
                similarity=similarity,
                tokens=weight,
                label=f"fonction {signature_a.name} ↔ {signature_b.name}",
            )
        )

    # Similarité moyenne des paires × couverture (les fonctions non appariées
    # font baisser le score). Deux fichiers identiques donnent exactement 1.
    score = (
        min(1.0, 2.0 * matched_similarity / total_weight) if total_weight else 0.0
    )
    return score, matches, {
        "available": True,
        "ref_functions": len(functions_a),
        "cand_functions": len(functions_b),
        "matched_functions": len(pairs),
        "assignment": method,
        "pairs": [
            {
                "ref": functions_a[i].name,
                "cand": functions_b[j].name,
                "similarity": round(similarities[i][j], 6),
                "ref_lines": [functions_a[i].node.start_line, functions_a[i].node.end_line],
                "cand_lines": [functions_b[j].node.start_line, functions_b[j].node.end_line],
                "params": [functions_a[i].params, functions_b[j].params],
                "recursion": [functions_a[i].recursion, functions_b[j].recursion],
            }
            for i, j in pairs
        ],
    }


def _correspondances_sequence(
    categories_a: Sequence[str],
    nodes_a: Sequence[AbsNode],
    categories_b: Sequence[str],
    nodes_b: Sequence[AbsNode],
    min_tile: int = 3,
) -> list[Match]:
    """Fragments issus des tuiles GST sur les séquences de catégories."""
    from .level2_tokens import pavage_glouton_jetons

    if not categories_a or not categories_b:
        return []
    tiles = pavage_glouton_jetons(
        categories_a,
        categories_b,
        max(1, min(min_tile, len(categories_a), len(categories_b))),
    )
    matches: list[Match] = []
    for tile in tiles:
        ref_nodes = nodes_a[tile.ref_start : tile.ref_start + tile.length]
        cand_nodes = nodes_b[tile.cand_start : tile.cand_start + tile.length]
        if not ref_nodes or not cand_nodes:
            continue
        matches.append(
            Match(
                ref_start=min(node.start_line for node in ref_nodes),
                ref_end=max(node.end_line for node in ref_nodes),
                cand_start=min(node.start_line for node in cand_nodes),
                cand_end=max(node.end_line for node in cand_nodes),
                similarity=1.0,
                tokens=tile.length,
                label="structure abstraite",
            )
        )
    return merge_matches(matches)


def _noeuds_structurels(root: AbsNode) -> tuple[list[str], list[AbsNode]]:
    nodes = [node for node in root.walk() if node is not root]
    return [categorie_canonique(node.category) for node in nodes], nodes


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


# ---------------------------------------------------------------------------
# Comparaison
# ---------------------------------------------------------------------------


def compare(
    ref: str,
    cand: str,
    *,
    language: str | None = None,
    lang: str | None = None,
    language_ref: str | None = None,
    language_cand: str | None = None,
    weights: Mapping[str, float] | None = None,
    same_language_weight: float = DEFAULT_SAME_LANGUAGE_WEIGHT,
    k: int = 5,
    window: int = 4,
    min_tile: int | None = None,
    combine_same_language: bool = True,
) -> Result:
    """Compare deux sources au niveau structurel.

    Parameters
    ----------
    weights:
        Poids de ``sequence``, ``profile``, ``functions`` et ``merkle``.
    same_language_weight:
        Poids du niveau 2 lorsque les deux fichiers partagent le même langage.
        0 désactive pratiquement la combinaison.
    k, window, min_tile:
        Transmis au niveau 2 pour la combinaison même-langage.
    combine_same_language:
        Autorise la combinaison avec le score du niveau 2.
    """
    explicit = language or lang
    ref_text = normalize_newlines(ref)
    cand_text = normalize_newlines(cand)
    ref_lang = canonical_language(language_ref or explicit) or detect_language(None, ref_text)
    cand_lang = canonical_language(language_cand or explicit) or detect_language(None, cand_text)
    chosen_weights = _valider_poids(weights)
    same_language_weight = max(0.0, min(1.0, float(same_language_weight)))

    if not ref_text.strip() and not cand_text.strip():
        return Result(
            score=1.0,
            matches=[],
            details={
                "level": 3,
                "note": "deux fichiers vides",
                "languages": {"ref": ref_lang, "cand": cand_lang},
            },
        )
    if not ref_text.strip() or not cand_text.strip():
        return Result(
            score=0.0,
            matches=[],
            details={
                "level": 3,
                "note": "un fichier est vide",
                "languages": {"ref": ref_lang, "cand": cand_lang},
            },
        )

    root_ref, ref_lang, fallback_ref = arbre_abstrait(ref_text, ref_lang)
    root_cand, cand_lang, fallback_cand = arbre_abstrait(cand_text, cand_lang)

    categories_ref, nodes_ref = _noeuds_structurels(root_ref)
    categories_cand, nodes_cand = _noeuds_structurels(root_cand)

    sequence_details = similarite_sequence(categories_ref, categories_cand)
    profile_ref = construire_profil(root_ref)
    profile_cand = construire_profil(root_cand)
    profile_score = similarite_profil(profile_ref, profile_cand)

    function_score, function_matches, function_details = similarite_fonctions(
        root_ref, root_cand
    )

    merkle_ref = empreintes_merkle(root_ref)
    merkle_cand = empreintes_merkle(root_cand)
    merkle_score = _jaccard_compteurs(merkle_ref, merkle_cand)

    structural_parts: list[tuple[float, float]] = [
        (sequence_details["score"], chosen_weights["sequence"]),
        (profile_score, chosen_weights["profile"]),
        (merkle_score, chosen_weights["merkle"]),
    ]
    if function_score is not None:
        structural_parts.append((function_score, chosen_weights["functions"]))
    structural_score = weighted_average(structural_parts)

    # Fragments : fonctions alignées si possible, sinon grands blocs abstraits.
    matches: list[Match] = []
    if function_matches:
        matches = merge_matches(function_matches)
    elif categories_ref and categories_cand:
        matches = _correspondances_sequence(
            categories_ref,
            nodes_ref,
            categories_cand,
            nodes_cand,
            min_tile=min_tile if min_tile is not None else 3,
        )

    level2_details: dict[str, Any] | None = None
    score = structural_score
    if combine_same_language and ref_lang is not None and ref_lang == cand_lang:
        from .level2_tokens import compare as compare_level2

        level2_result = compare_level2(
            ref_text,
            cand_text,
            language_ref=ref_lang,
            language_cand=cand_lang,
            k=k,
            window=window,
            min_tile=min_tile,
        )
        score = clamp01(
            (1.0 - same_language_weight) * structural_score
            + same_language_weight * level2_result.score
        )
        level2_details = {
            "score": round(level2_result.score, 6),
            "metrics": level2_result.details.get("metrics"),
        }
        if not matches:
            matches = level2_result.matches

    return Result(
        score=score,
        matches=matches,
        details={
            "level": 3,
            "languages": {"ref": ref_lang, "cand": cand_lang},
            "same_language": ref_lang is not None and ref_lang == cand_lang,
            "fallback": {"ref": fallback_ref, "cand": fallback_cand},
            "metrics": {
                "sequence": round(sequence_details["score"], 6),
                "profile": round(profile_score, 6),
                "functions": (
                    round(function_score, 6) if function_score is not None else None
                ),
                "merkle": round(merkle_score, 6),
                "structural": round(structural_score, 6),
            },
            "sequence": {
                "ngram3": round(sequence_details["ngram3"], 6),
                "ngram4": round(sequence_details["ngram4"], 6),
                "gst": round(sequence_details["gst"], 6),
            },
            "weights": chosen_weights,
            "same_language_weight": same_language_weight,
            "level2": level2_details,
            "profiles": {
                "ref": profile_ref.metadata,
                "cand": profile_cand.metadata,
            },
            "function_details": function_details,
            "abstract_nodes": {
                "ref": len(categories_ref),
                "cand": len(categories_cand),
            },
            "empreintes_merkle": {
                "ref": len(merkle_ref),
                "cand": len(merkle_cand),
            },
            "tree_sitter": {
                "available": tree_sitter_available(ref_lang)
                or tree_sitter_available(cand_lang),
                "ref_fallback": fallback_ref,
                "cand_fallback": fallback_cand,
            },
        },
    )


__all__ = [
    "CATEGORIES",
    "DEFAULT_SAME_LANGUAGE_WEIGHT",
    "DEFAULT_WEIGHTS",
    "AbsNode",
    "FunctionInfo",
    "StructureProfile",
    "arbre_abstrait",
    "construire_profil",
    "compare",
    "similarite_cosinus",
    "extraire_fonctions",
    "similarite_fonctions",
    "empreintes_merkle",
    "categories_prefixees",
    "similarite_profil",
    "similarite_sequence",
]
