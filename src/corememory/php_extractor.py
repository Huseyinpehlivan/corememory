"""PHP symbol, call, include and SQL table extraction on top of Tree-sitter.

Calls are stored as tagged names so that the resolver can keep functions,
methods and classes apart:

- `fn:name`            plain function call (or a callback passed by name)
- `method:name`        call on an object whose class is unknown
- `static:Class.name`  `Class::name()`, `self::name()` or `$this->name()`
- `new:Class`          object creation

Calls made outside any function belong to the file itself, because PHP page
scripts do most of their work at the top level.

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import re
from typing import Any

from .graph_indexer import (
    INLINE_JS,
    ExtractedFile,
    ExtractedSymbol,
    _first_signature_line,
    _sha256_bytes,
    _SQL_STOPWORDS,
)

_CLASS_TYPES = frozenset(
    {"class_declaration", "interface_declaration", "trait_declaration", "enum_declaration"}
)
_INCLUDE_TYPES = frozenset(
    {
        "require_expression",
        "require_once_expression",
        "include_expression",
        "include_once_expression",
    }
)
_STRING_TYPES = frozenset({"string", "encapsed_string", "heredoc", "nowdoc"})
# Built-ins that receive a function name as a string argument.
_CALLBACK_TAKERS = frozenset(
    {
        "array_filter",
        "array_map",
        "array_reduce",
        "array_walk",
        "array_walk_recursive",
        "call_user_func",
        "call_user_func_array",
        "header_register_callback",
        "ob_start",
        "preg_replace_callback",
        "register_shutdown_function",
        "set_error_handler",
        "set_exception_handler",
        "spl_autoload_register",
        "uasort",
        "uksort",
        "usort",
    }
)
_IDENT_RE = re.compile(r"[A-Za-z_\x80-\uffff][\w\x80-\uffff]*")
_SQL_START_RE = re.compile(
    # All upper or all lower case: "Select from the list" and "From John" are interface text.
    r"^[\s'\"(]*(?:<<<\s*['\"]?\w+['\"]?\s+)?[\s(]*"
    r"(?:SELECT|INSERT|UPDATE|DELETE|REPLACE|CREATE|ALTER|TRUNCATE|DROP|WITH|UNION|FROM|"
    r"(?:LEFT|RIGHT|INNER|CROSS|OUTER|NATURAL)\b[\s\w]*?JOIN|JOIN|"
    r"select|insert|update|delete|replace|create|alter|truncate|drop|with)\b"
)
_SQL_NAME = r"(?:`?[A-Za-z_]\w*`?\.)?`?([A-Za-z_]\w{1,63})`?(?![\w(])"
_PHP_TABLE_RES = (
    re.compile(
        r"\b(?:FROM|JOIN|INTO|TRUNCATE(?:\s+TABLE)?|"
        r"(?:CREATE|ALTER|DROP)\s+(?:TEMPORARY\s+)?TABLE(?:\s+IF\s+(?:NOT\s+)?EXISTS)?)\s+" + _SQL_NAME,
        re.IGNORECASE,
    ),
    re.compile(r"\bINSERT\s+(?:IGNORE\s+)?INTO\s+(?:`?\w+`?\.)?`?([A-Za-z_]\w{1,63})`?", re.IGNORECASE),
    re.compile(r"\bUPDATE\s+(?:IGNORE\s+)?" + _SQL_NAME + r"[^;]*?\bSET\b", re.IGNORECASE),
)
_INLINE_JS_RE = re.compile(r"^[ \t]*(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\([^){\n]*\)?", re.MULTILINE)


def _sql_tables(text: str) -> set[str]:
    if not _SQL_START_RE.match(text):
        return set()
    return {
        m.group(1).lower()
        for regex in _PHP_TABLE_RES
        for m in regex.finditer(text)
        if m.group(1).lower() not in _SQL_STOPWORDS and len(m.group(1)) > 2
    }


def extract_php(rel_path: str, source: bytes, parser: Any) -> ExtractedFile:
    """Parse one PHP file into symbols with full line ranges, calls and tables."""
    tree = parser.parse(source)
    ef = ExtractedFile(
        rel_path=rel_path,
        language="php",
        content_hash=_sha256_bytes(source),
        line_count=max(1, len(source.decode("utf-8", errors="replace").splitlines())),
    )
    by_qualname: dict[str, ExtractedSymbol] = {}

    def _text(node: Any) -> str:
        return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")

    def _leaf(node: Any) -> str:
        """Last segment of a possibly namespaced name."""
        return _text(node).rsplit("\\", 1)[-1].strip()

    def _add_symbol(node: Any, name: str, full_name: str) -> ExtractedSymbol:
        qualname = f"{rel_path}::{full_name}"
        existing = by_qualname.get(qualname)
        if existing is not None:  # the same function declared in two branches
            return existing
        sig_start = next(
            (c.start_byte for c in node.children if c.type not in ("attribute_list", "comment")),
            node.start_byte,
        )
        # Signatures are synced, so they must end before the body starts.
        body = node.child_by_field_name("body")
        sig_end = body.start_byte if body is not None else node.end_byte
        sym = ExtractedSymbol(
            name=name,
            qualname=qualname,
            kind="symbol",
            signature=_first_signature_line(source, sig_start, sig_end),
            start_line=node.start_point[0] + 1,
            end_line=node.end_point[0] + 1,
            content_hash=_sha256_bytes(source[node.start_byte : node.end_byte]),
        )
        by_qualname[qualname] = sym
        ef.symbols.append(sym)
        return sym

    def _record_call(tag: str, node: Any, owner: ExtractedSymbol | None) -> None:
        if owner is not None:
            owner.calls.add(tag)
        else:
            ef.calls.setdefault(tag, node.start_point[0] + 1)

    def _callback_names(call: Any) -> list[str]:
        args = call.child_by_field_name("arguments")
        names: list[str] = []
        for arg in args.named_children if args is not None else []:
            inner = arg.named_children[-1] if arg.type == "argument" and arg.named_children else arg
            if inner.type in ("string", "encapsed_string"):
                value = _text(inner).strip("'\"")
                if _IDENT_RE.fullmatch(value):
                    names.append(value)
        return names

    def _visit_call(node: Any, class_name: str, owner: ExtractedSymbol | None) -> None:
        ntype = node.type
        if ntype == "function_call_expression":
            fn = node.child_by_field_name("function")
            if fn is not None and fn.type in ("name", "qualified_name", "relative_name"):
                called = _leaf(fn)
                _record_call(f"fn:{called}", node, owner)
                if called.lower() in _CALLBACK_TAKERS:
                    for cb in _callback_names(node):
                        _record_call(f"fn:{cb}", node, owner)
        elif ntype in ("member_call_expression", "nullsafe_member_call_expression"):
            name = node.child_by_field_name("name")
            if name is not None and name.type == "name":
                obj = node.child_by_field_name("object")
                if class_name and obj is not None and _text(obj) == "$this":
                    _record_call(f"static:{class_name}.{_text(name)}", node, owner)
                else:
                    _record_call(f"method:{_text(name)}", node, owner)
        elif ntype == "scoped_call_expression":
            name = node.child_by_field_name("name")
            scope = node.child_by_field_name("scope")
            if name is not None and name.type == "name" and scope is not None:
                scope_name = _leaf(scope)
                if scope_name.lower() in ("self", "static") and class_name:
                    scope_name = class_name
                if scope.type in ("name", "qualified_name") or scope_name == class_name:
                    _record_call(f"static:{scope_name}.{_text(name)}", node, owner)
                else:  # parent:: or $object::
                    _record_call(f"method:{_text(name)}", node, owner)
        elif ntype == "object_creation_expression":
            target = next((c for c in node.children if c.type in ("name", "qualified_name")), None)
            if target is not None:
                created = _leaf(target)
                if created.lower() in ("self", "static") and class_name:
                    created = class_name
                _record_call(f"new:{created}", node, owner)

    def _visit_inline_js(node: Any) -> None:
        for m in _INLINE_JS_RE.finditer(_text(node)):
            line = node.start_point[0] + 1 + _text(node).count("\n", 0, m.start())
            qualname = f"{rel_path}::script.{m.group(1)}"
            if qualname in by_qualname:
                continue
            sym = ExtractedSymbol(
                name=m.group(1),
                qualname=qualname,
                kind="symbol",
                signature=m.group(0).strip()[:180],
                start_line=line,
                end_line=line,
                content_hash=_sha256_bytes(m.group(0).encode("utf-8")),
                language=INLINE_JS,
            )
            by_qualname[qualname] = sym
            ef.symbols.append(sym)

    # Iterative walk: long string concatenations nest deeper than Python's recursion limit.
    stack: list[tuple[Any, str, ExtractedSymbol | None]] = [(tree.root_node, "", None)]
    while stack:
        node, class_name, owner = stack.pop()
        ntype = node.type
        child_class, child_owner = class_name, owner

        if ntype == "function_definition" or ntype in _CLASS_TYPES:
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                name = _text(name_node)
                child_owner = _add_symbol(node, name, name)
                child_class = name if ntype in _CLASS_TYPES else ""
        elif ntype == "method_declaration" and class_name:
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                name = _text(name_node)
                child_owner = _add_symbol(node, name, f"{class_name}.{name}")
        elif ntype in _INCLUDE_TYPES:
            parts = [_text(s).strip("'\"") for s in _descendants(node, ("string", "encapsed_string"))]
            path = "".join(parts).replace("\\", "/")
            if path.lower().endswith((".php", ".inc", ".phtml")) and "$" not in path:
                ef.imports.add(f"inc:{path}")
        elif ntype == "namespace_use_clause":
            target = next((c for c in node.children if c.type in ("qualified_name", "name")), None)
            if target is not None:
                ef.imports.add(f"use:{_leaf(target)}")
        elif ntype in _STRING_TYPES:
            tables = owner.tables if owner is not None else ef.tables
            tables.update(_sql_tables(_text(node)))
        elif ntype == "text":
            _visit_inline_js(node)
        else:
            _visit_call(node, class_name, owner)

        for child in reversed(node.children):
            # Methods of an anonymous class must not be recorded under the enclosing class.
            anonymous = child.type == "declaration_list" and ntype in (
                "object_creation_expression",
                "anonymous_class",
            )
            stack.append((child, "" if anonymous else child_class, child_owner))
    return ef


def _descendants(node: Any, types: tuple[str, ...]) -> list[Any]:
    found: list[Any] = []
    stack = [node]
    while stack:
        cur = stack.pop()
        if cur.type in types:
            found.append(cur)
            continue
        stack.extend(reversed(cur.children))
    return found
