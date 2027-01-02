"""Zero-token deterministic structural code graph indexer (Graphify layer).

Uses Tree-sitter grammars (Python, JavaScript, TypeScript, TSX) with standard-library
fallbacks to compile files, functions, classes, API endpoints, SQL tables, and docs
into a persistent skeleton graph without calling any LLM.

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import ast
import hashlib
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .scrubber import normalize_rel_path
from .store import BrainStore, make_node_id

DEFAULT_IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "node_modules",
        ".next",
        "dist",
        "build",
        "graphify-out",
        "coverage",
        "data",
        "backups",
        ".local",
    }
)

SUPPORTED_EXTENSIONS: dict[str, str] = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".sql": "sql",
    ".md": "markdown",
    ".php": "php",
    ".go": "go",
}

_ROUTE_RE = re.compile(
    r"""(?:@|\b)(?:app|router|api|bp)\.(get|post|put|delete|patch)\s*\(\s*['"]([^'"]+)['"]""",
    re.IGNORECASE,
)
_SQL_TABLE_RE = re.compile(
    r"""\b(?:CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?|SELECT\s+[^;\n]{1,140}?\s+FROM|DELETE\s+FROM|INSERT\s+(?:OR\s+[A-Z]+\s+)?INTO)\s+[`"']?([A-Za-z_][A-Za-z0-9_]{1,63})[`"']?""",
    re.IGNORECASE,
)
_SQL_STOPWORDS = frozenset(
    {
        "select",
        "where",
        "values",
        "set",
        "null",
        "stdin",
        "dual",
        "sqlite_master",
        "information_schema",
    }
)


@dataclass
class ExtractedSymbol:
    name: str
    qualname: str
    kind: str  # "symbol" | "endpoint" | "table" | "doc"
    signature: str
    start_line: int
    end_line: int
    content_hash: str
    calls: set[str] = field(default_factory=set)
    routes: list[tuple[str, str]] = field(default_factory=list)
    tables: set[str] = field(default_factory=set)


@dataclass
class ExtractedFile:
    rel_path: str
    language: str
    content_hash: str
    line_count: int
    imports: set[str] = field(default_factory=set)
    symbols: list[ExtractedSymbol] = field(default_factory=list)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def _load_ts_parser(lang_name: str) -> Any | None:
    """Lazy-load a Tree-sitter parser for the requested grammar if installed."""
    try:
        import tree_sitter
    except ImportError:
        return None

    try:
        if lang_name == "python":
            import tree_sitter_python

            lang = tree_sitter.Language(tree_sitter_python.language())
        elif lang_name == "javascript":
            import tree_sitter_javascript

            lang = tree_sitter.Language(tree_sitter_javascript.language())
        elif lang_name == "typescript":
            import tree_sitter_typescript

            lang = tree_sitter.Language(tree_sitter_typescript.language_typescript())
        elif lang_name == "tsx":
            import tree_sitter_typescript

            lang = tree_sitter.Language(tree_sitter_typescript.language_tsx())
        else:
            return None
        return tree_sitter.Parser(lang)
    except Exception:
        return None


def _first_signature_line(source_bytes: bytes, start_byte: int, end_byte: int) -> str:
    snippet = source_bytes[start_byte:min(end_byte, start_byte + 260)].decode("utf-8", errors="replace")
    first = snippet.splitlines()[0].strip() if snippet else ""
    first = re.sub(r"\s*\{\s*$", "", first)
    first = re.sub(r"\s*:\s*$", "", first)
    return first[:200]


def _extract_tables_and_routes(text: str) -> tuple[list[tuple[str, str]], set[str]]:
    routes = [(m.group(1).upper(), m.group(2)) for m in _ROUTE_RE.finditer(text)]
    tables = {
        m.group(1).lower()
        for m in _SQL_TABLE_RE.finditer(text)
        if m.group(1).lower() not in _SQL_STOPWORDS and len(m.group(1)) > 2
    }
    return routes, tables


def _extract_python_treesitter(rel_path: str, source_bytes: bytes, parser: Any) -> ExtractedFile:
    tree = parser.parse(source_bytes)
    text = source_bytes.decode("utf-8", errors="replace")
    ef = ExtractedFile(
        rel_path=rel_path,
        language="python",
        content_hash=_sha256_bytes(source_bytes),
        line_count=max(1, len(text.splitlines())),
    )

    def _collect_calls(node: Any) -> set[str]:
        calls: set[str] = set()
        stack = [node]
        while stack:
            cur = stack.pop()
            if cur.type == "call":
                fn = cur.child_by_field_name("function")
                if fn is not None:
                    if fn.type == "identifier":
                        calls.add(source_bytes[fn.start_byte:fn.end_byte].decode("utf-8", errors="replace"))
                    elif fn.type == "attribute":
                        attr = fn.child_by_field_name("attribute")
                        if attr is not None:
                            calls.add(
                                source_bytes[attr.start_byte:attr.end_byte].decode("utf-8", errors="replace")
                            )
            stack.extend(cur.children)
        return calls

    def _walk(node: Any, class_prefix: str = "") -> None:
        for child in node.children:
            ctype = child.type
            if ctype in ("import_statement", "import_from_statement"):
                imp_txt = source_bytes[child.start_byte:child.end_byte].decode("utf-8", errors="replace")
                for mod in re.findall(r"(?:from|import)\s+([A-Za-z0-9_.]+)", imp_txt):
                    ef.imports.add(mod)
            elif ctype == "decorated_definition":
                full_txt = source_bytes[child.start_byte:child.end_byte].decode("utf-8", errors="replace")
                inner = child.child_by_field_name("definition")
                if inner is not None and inner.type in ("function_definition", "class_definition"):
                    _record_py_def(inner, class_prefix, decorator_source=full_txt, outer_node=child)
            elif ctype in ("function_definition", "class_definition"):
                _record_py_def(child, class_prefix)

    def _record_py_def(
        def_node: Any,
        class_prefix: str,
        decorator_source: str = "",
        outer_node: Any | None = None,
    ) -> None:
        name_node = def_node.child_by_field_name("name")
        if name_node is None:
            return
        sym_name = source_bytes[name_node.start_byte:name_node.end_byte].decode("utf-8", errors="replace")
        span_node = outer_node or def_node
        body_bytes = source_bytes[span_node.start_byte:span_node.end_byte]
        body_text = decorator_source or body_bytes.decode("utf-8", errors="replace")
        full_name = f"{class_prefix}.{sym_name}" if class_prefix else sym_name
        qualname = f"{rel_path}::{full_name}"
        sig = _first_signature_line(source_bytes, def_node.start_byte, def_node.end_byte)
        routes, tables = _extract_tables_and_routes(body_text)

        ef.symbols.append(
            ExtractedSymbol(
                name=sym_name,
                qualname=qualname,
                kind="symbol",
                signature=sig,
                start_line=span_node.start_point[0] + 1,
                end_line=span_node.end_point[0] + 1,
                content_hash=_sha256_bytes(body_bytes),
                calls=_collect_calls(def_node),
                routes=routes,
                tables=tables,
            )
        )

        if def_node.type == "class_definition":
            body = def_node.child_by_field_name("body")
            if body is not None:
                _walk(body, class_prefix=full_name)

    _walk(tree.root_node)
    return ef


def _extract_python_ast_fallback(rel_path: str, source_bytes: bytes) -> ExtractedFile:
    text = source_bytes.decode("utf-8", errors="replace")
    lines = text.splitlines()
    ef = ExtractedFile(
        rel_path=rel_path,
        language="python",
        content_hash=_sha256_bytes(source_bytes),
        line_count=max(1, len(lines)),
    )
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return ef

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                ef.imports.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            ef.imports.add(node.module)

    def _visit_defs(body: list[ast.stmt], prefix: str = "") -> None:
        for stmt in body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                full_name = f"{prefix}.{stmt.name}" if prefix else stmt.name
                start = getattr(stmt, "lineno", 1)
                end = getattr(stmt, "end_lineno", start)
                seg = "\n".join(lines[start - 1 : end])
                calls: set[str] = set()
                for sub in ast.walk(stmt):
                    if isinstance(sub, ast.Call):
                        if isinstance(sub.func, ast.Name):
                            calls.add(sub.func.id)
                        elif isinstance(sub.func, ast.Attribute):
                            calls.add(sub.func.attr)
                routes, tables = _extract_tables_and_routes(seg)
                ef.symbols.append(
                    ExtractedSymbol(
                        name=stmt.name,
                        qualname=f"{rel_path}::{full_name}",
                        kind="symbol",
                        signature=lines[start - 1].strip()[:200] if start <= len(lines) else stmt.name,
                        start_line=start,
                        end_line=end,
                        content_hash=_sha256_bytes(seg.encode("utf-8")),
                        calls=calls,
                        routes=routes,
                        tables=tables,
                    )
                )
                if isinstance(stmt, ast.ClassDef):
                    _visit_defs(stmt.body, prefix=full_name)

    _visit_defs(tree.body)
    return ef


def _extract_js_ts_treesitter(rel_path: str, lang: str, source_bytes: bytes, parser: Any) -> ExtractedFile:
    tree = parser.parse(source_bytes)
    text = source_bytes.decode("utf-8", errors="replace")
    ef = ExtractedFile(
        rel_path=rel_path,
        language=lang,
        content_hash=_sha256_bytes(source_bytes),
        line_count=max(1, len(text.splitlines())),
    )

    for mod in re.findall(r"""(?:from|require\()\s*['"]([^'"]+)['"]""", text):
        ef.imports.add(mod)

    def _collect_calls(node: Any) -> set[str]:
        calls: set[str] = set()
        stack = [node]
        while stack:
            cur = stack.pop()
            if cur.type == "call_expression":
                fn = cur.child_by_field_name("function")
                if fn is not None:
                    if fn.type == "identifier":
                        calls.add(source_bytes[fn.start_byte:fn.end_byte].decode("utf-8", errors="replace"))
                    elif fn.type == "member_expression":
                        prop = fn.child_by_field_name("property")
                        if prop is not None:
                            calls.add(
                                source_bytes[prop.start_byte:prop.end_byte].decode("utf-8", errors="replace")
                            )
            stack.extend(cur.children)
        return calls

    stack = [tree.root_node]
    while stack:
        cur = stack.pop()
        ctype = cur.type
        sym_name = ""
        if ctype in ("function_declaration", "class_declaration", "method_definition"):
            nm = cur.child_by_field_name("name")
            if nm is not None:
                sym_name = source_bytes[nm.start_byte:nm.end_byte].decode("utf-8", errors="replace")
        elif ctype == "variable_declarator":
            nm = cur.child_by_field_name("name")
            val = cur.child_by_field_name("value")
            if nm is not None and val is not None and val.type in ("arrow_function", "function_expression"):
                sym_name = source_bytes[nm.start_byte:nm.end_byte].decode("utf-8", errors="replace")

        if sym_name:
            body_bytes = source_bytes[cur.start_byte:cur.end_byte]
            body_text = body_bytes.decode("utf-8", errors="replace")
            routes, tables = _extract_tables_and_routes(body_text)
            ef.symbols.append(
                ExtractedSymbol(
                    name=sym_name,
                    qualname=f"{rel_path}::{sym_name}",
                    kind="symbol",
                    signature=_first_signature_line(source_bytes, cur.start_byte, cur.end_byte),
                    start_line=cur.start_point[0] + 1,
                    end_line=cur.end_point[0] + 1,
                    content_hash=_sha256_bytes(body_bytes),
                    calls=_collect_calls(cur),
                    routes=routes,
                    tables=tables,
                )
            )
        stack.extend(reversed(cur.children))
    return ef


def _extract_lightweight(rel_path: str, lang: str, source_bytes: bytes) -> ExtractedFile:
    text = source_bytes.decode("utf-8", errors="replace")
    lines = text.splitlines()
    ef = ExtractedFile(
        rel_path=rel_path,
        language=lang,
        content_hash=_sha256_bytes(source_bytes),
        line_count=max(1, len(lines)),
    )

    if lang == "markdown":
        for idx, line in enumerate(lines, start=1):
            m = re.match(r"^(#{1,3})\s+(.+)$", line.strip())
            if m:
                heading = m.group(2).strip()[:120]
                ef.symbols.append(
                    ExtractedSymbol(
                        name=heading,
                        qualname=f"{rel_path}#{heading}",
                        kind="doc",
                        signature=line.strip()[:160],
                        start_line=idx,
                        end_line=idx,
                        content_hash=_sha256_bytes(line.encode("utf-8")),
                    )
                )
    elif lang == "sql":
        for idx, line in enumerate(lines, start=1):
            m = re.search(
                r"\bCREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+[`\"']?([A-Za-z_][A-Za-z0-9_]*)[`\"']?",
                line,
                re.IGNORECASE,
            )
            if m:
                tbl = m.group(1).lower()
                ef.symbols.append(
                    ExtractedSymbol(
                        name=tbl,
                        qualname=f"table::{tbl}",
                        kind="table",
                        signature=line.strip()[:180],
                        start_line=idx,
                        end_line=idx,
                        content_hash=_sha256_bytes(line.encode("utf-8")),
                    )
                )
    else:
        for idx, line in enumerate(lines, start=1):
            m = re.match(
                r"^\s*(?:export\s+(?:default\s+)?)?(?:public\s+|private\s+|protected\s+|async\s+)?(?:function|func|class)\s+([A-Za-z_][A-Za-z0-9_]*)",
                line,
            )
            if m:
                sname = m.group(1)
                ef.symbols.append(
                    ExtractedSymbol(
                        name=sname,
                        qualname=f"{rel_path}::{sname}",
                        kind="symbol",
                        signature=line.strip()[:180],
                        start_line=idx,
                        end_line=idx,
                        content_hash=_sha256_bytes(line.encode("utf-8")),
                    )
                )
    return ef


def detect_git_head(project_root: Path) -> str:
    """Return short HEAD commit SHA if `project_root` (or single child repo) is inside Git."""
    def _rev_parse(target: Path) -> str:
        try:
            proc = subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"],
                cwd=str(target),
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if proc.returncode == 0:
                return proc.stdout.strip()
        except Exception:
            pass
        return ""

    direct = _rev_parse(project_root)
    if direct:
        return direct
    try:
        git_children = [
            child
            for child in sorted(project_root.iterdir())
            if child.is_dir() and not child.name.startswith(".") and (child / ".git").exists()
        ]
        if len(git_children) == 1:
            return _rev_parse(git_children[0])
    except OSError:
        pass
    return ""


class GraphIndexer:
    """Incremental zero-token structural code indexer writing to `BrainStore`."""

    def __init__(self, store: BrainStore) -> None:
        self.store = store
        self._parsers: dict[str, Any] = {}

    def _get_parser(self, lang: str) -> Any | None:
        if lang not in self._parsers:
            self._parsers[lang] = _load_ts_parser(lang)
        return self._parsers[lang]

    def parse_file(self, project_root: Path, file_path: Path) -> ExtractedFile | None:
        ext = file_path.suffix.lower()
        lang = SUPPORTED_EXTENSIONS.get(ext)
        if not lang:
            return None
        try:
            raw = file_path.read_bytes()
        except OSError:
            return None
        # Skip binary or huge generated files (> 1 MB)
        if len(raw) > 1_048_576 or b"\x00" in raw[:4096]:
            return None

        rel_path = normalize_rel_path(file_path, root=project_root)
        parser = self._get_parser(lang)
        if lang == "python":
            if parser is not None:
                return _extract_python_treesitter(rel_path, raw, parser)
            return _extract_python_ast_fallback(rel_path, raw)
        if lang in ("javascript", "typescript", "tsx") and parser is not None:
            return _extract_js_ts_treesitter(rel_path, lang, raw, parser)
        return _extract_lightweight(rel_path, lang, raw)

    def index_project(
        self,
        project_id: str,
        project_root: str | Path,
        *,
        ignored_dirs: set[str] | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """Incrementally index a codebase directory into the CoreMemory skeleton graph."""
        root = Path(project_root).resolve()
        if not root.is_dir():
            raise FileNotFoundError(f"Project directory not found: {root}")

        commit_sha = detect_git_head(root)
        self.store.ensure_project(
            project_id,
            display_name=project_id,
            last_indexed_commit=commit_sha,
        )

        skip_dirs = set(DEFAULT_IGNORED_DIRS) | (ignored_dirs or set())
        existing_rows = self.store.conn.execute(
            "SELECT rel_path, content_hash FROM nodes WHERE project_id = ? AND kind = 'file'",
            (project_id,),
        ).fetchall()
        existing_hashes = {r["rel_path"]: r["content_hash"] for r in existing_rows}

        seen_paths: set[str] = set()
        tree_hashes: dict[str, str] = {}
        extracted_files: list[ExtractedFile] = []
        skipped_unchanged = 0

        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in skip_dirs and not d.startswith(".git"))
            for fname in sorted(filenames):
                fpath = Path(dirpath) / fname
                if fpath.suffix.lower() not in SUPPORTED_EXTENSIONS:
                    continue
                rel = normalize_rel_path(fpath, root=root)
                seen_paths.add(rel)
                try:
                    raw_hash = _sha256_bytes(fpath.read_bytes())
                except OSError:
                    continue
                tree_hashes[rel] = raw_hash
                if not force and existing_hashes.get(rel) == raw_hash:
                    skipped_unchanged += 1
                    continue
                parsed = self.parse_file(root, fpath)
                if parsed is not None:
                    extracted_files.append(parsed)

        if not commit_sha and tree_hashes:
            manifest = "\n".join(f"{rel}:{tree_hashes[rel]}" for rel in sorted(tree_hashes))
            commit_sha = "tree-" + _sha256_bytes(manifest.encode("utf-8"))[:7]
            self.store.ensure_project(
                project_id,
                display_name=project_id,
                last_indexed_commit=commit_sha,
            )

        # Prune deleted files
        deleted_paths = set(existing_hashes.keys()) - seen_paths
        for del_rel in deleted_paths:
            self.store.delete_file_subgraph(project_id, del_rel)

        # Pass 1: Persist modified/new files, symbols, endpoints, tables
        indexed_symbols = 0
        for ef in extracted_files:
            self.store.delete_file_subgraph(project_id, ef.rel_path)
            file_nid = self.store.upsert_node(
                project_id,
                kind="file",
                qualname=ef.rel_path,
                rel_path=ef.rel_path,
                signature=f"{ef.language} ({ef.line_count} lines)",
                start_line=1,
                end_line=ef.line_count,
                content_hash=ef.content_hash,
                language=ef.language,
                commit=False,
            )
            for sym in ef.symbols:
                sym_nid = self.store.upsert_node(
                    project_id,
                    kind=sym.kind,
                    qualname=sym.qualname,
                    rel_path=ef.rel_path,
                    signature=sym.signature,
                    start_line=sym.start_line,
                    end_line=sym.end_line,
                    content_hash=sym.content_hash,
                    language=ef.language,
                    commit=False,
                )
                indexed_symbols += 1
                self.store.upsert_edge(project_id, file_nid, sym_nid, "DEFINES", commit=False)

                for method, route_path in sym.routes:
                    ep_qual = f"{method} {route_path}"
                    ep_nid = self.store.upsert_node(
                        project_id,
                        kind="endpoint",
                        qualname=ep_qual,
                        rel_path=ef.rel_path,
                        signature=f"{ep_qual} -> {sym.name}",
                        start_line=sym.start_line,
                        end_line=sym.end_line,
                        content_hash=sym.content_hash,
                        language=ef.language,
                        commit=False,
                    )
                    self.store.upsert_edge(project_id, ep_nid, sym_nid, "EXPOSES_ROUTE", commit=False)

                for tbl in sym.tables:
                    tbl_nid = self.store.upsert_node(
                        project_id,
                        kind="table",
                        qualname=f"table::{tbl}",
                        signature=f"SQL table {tbl}",
                        language="sql",
                        commit=False,
                    )
                    self.store.upsert_edge(project_id, sym_nid, tbl_nid, "READS_TABLE", commit=False)

        self.store.conn.commit()

        # Pass 2: Resolve cross-file CALLS, TESTS, and IMPORTS against full project symbol table
        all_sym_rows = self.store.conn.execute(
            "SELECT node_id, qualname, rel_path FROM nodes WHERE project_id = ? AND kind = 'symbol'",
            (project_id,),
        ).fetchall()
        by_short_name: dict[str, list[str]] = {}
        for row in all_sym_rows:
            short = row["qualname"].split("::")[-1].split(".")[-1]
            by_short_name.setdefault(short, []).append(row["node_id"])

        all_file_rows = self.store.conn.execute(
            "SELECT node_id, rel_path FROM nodes WHERE project_id = ? AND kind = 'file'",
            (project_id,),
        ).fetchall()
        file_by_stem: dict[str, list[str]] = {}
        for frow in all_file_rows:
            stem = Path(frow["rel_path"]).stem
            file_by_stem.setdefault(stem, []).append(frow["node_id"])

        call_edges_created = 0
        for ef in extracted_files:
            file_nid = make_node_id(project_id, "file", ef.rel_path)
            is_test_file = "test" in Path(ef.rel_path).name.lower()

            for imp in ef.imports:
                imp_leaf = imp.split(".")[-1].split("/")[-1]
                for target_file_nid in file_by_stem.get(imp_leaf, [])[:3]:
                    self.store.upsert_edge(project_id, file_nid, target_file_nid, "IMPORTS", commit=False)

            for sym in ef.symbols:
                if sym.kind != "symbol":
                    continue
                src_nid = make_node_id(project_id, sym.kind, sym.qualname)
                is_test_sym = is_test_file or sym.name.startswith("test_")
                for called in sym.calls:
                    for dst_nid in by_short_name.get(called, [])[:4]:
                        if dst_nid == src_nid:
                            continue
                        rel_type = "TESTS" if is_test_sym else "CALLS"
                        self.store.upsert_edge(project_id, src_nid, dst_nid, rel_type, commit=False)
                        call_edges_created += 1

        if extracted_files or deleted_paths:
            self.store._enqueue_outbox(
                event_key=f"graph:{project_id}:{commit_sha or 'local'}:{len(extracted_files)}:{len(deleted_paths)}:{indexed_symbols}",
                project_id=project_id,
                payload_type="graph_skeleton_delta",
                payload={
                    "project_id": project_id,
                    "commit_ref": commit_sha,
                    "updated_files": [ef.rel_path for ef in extracted_files],
                    "deleted_files": sorted(deleted_paths),
                    "indexed_symbols": indexed_symbols,
                },
            )

        self.store.conn.commit()
        return {
            "project_id": project_id,
            "commit_ref": commit_sha,
            "files_indexed": len(extracted_files),
            "files_skipped_unchanged": skipped_unchanged,
            "files_pruned": len(deleted_paths),
            "symbols_indexed": indexed_symbols,
            "call_edges_linked": call_edges_created,
        }
