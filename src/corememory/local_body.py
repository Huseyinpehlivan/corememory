"""Local-only source bodies for `brain_graph` (never stored, never synced).

Bodies are read from disk at query time from the project root remembered by
`GraphIndexer` in the local `schema_meta` table. They are scrubbed, cut to a
token budget and returned to the local caller only. The Hub does not import
this module, and `local_body` is a `LOCAL_ONLY_KEYS` member, so the sync gate
drops it even if a caller copies a result into a payload.

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from .graph_indexer import GraphIndexer, _sha256_bytes, project_root_key
from .scrubber import scrub_text
from .store import BrainStore

DEFAULT_BODY_TOKENS = 1500
MIN_BODY_TOKENS = 50
MAX_BODY_TOKENS = 8000
# Conservative: measured code and Turkish text stays at or above this many UTF-8 bytes per token.
_BYTES_PER_TOKEN = 2.5

# Quoted literals assigned to secret-looking names: $db_pass = '..', 'token' => '..', define('X_KEY', '..')
_SECRET_NAME = (
    r"(?<![\w$-])[\w$-]*(?:pass|pwd|parola|sifre|şifre|secret|token|api_?key|hmac|anahtar|_key\b)\w*"
)
_VALUE = r"(['\"])((?:\\.|(?!\2)[^\\])+)\2"  # quoted literal, escaped quotes and line breaks included
_LITERAL_SECRET_RES = (
    re.compile(rf"(?is)({_SECRET_NAME}['\"\]]*\s*(?:=>|[=!]==?|\?\?=|=|:)\s*){_VALUE}"),
    re.compile(rf"(?is)(define\s*\(\s*['\"]{_SECRET_NAME}['\"]\s*,\s*){_VALUE}"),
    # $pass = getenv('X') ?: 'fallback'
    re.compile(rf"(?is)({_SECRET_NAME}[^;\n]{{0,200}}?(?:\?:|\?\?)\s*){_VALUE}"),
    # Third argument: new PDO(dsn, user, pass), mysqli_connect(host, user, pass), hash_hmac(algo, data, key)
    re.compile(
        r"(?is)(\b(?:PDO|mysqli|mysqli_connect|mysqli_real_connect|hash_hmac)\s*\("
        rf"(?:[^,;]{{0,300}},){{2}}\s*){_VALUE}"
    ),
    re.compile(rf"(?is)(CURLOPT_(?:USER|PROXYUSER)PWD\s*(?:,|=>)\s*){_VALUE}"),
    re.compile(rf"(?is)(\bIDENTIFIED\s+BY\s+){_VALUE}"),
)
_HEREDOC_SECRET_RE = re.compile(
    rf"(?is)({_SECRET_NAME}['\"\]]*\s*(?:=>|=)\s*<<<\s*['\"]?(\w+)['\"]?[^\n]*\n)(.*?)(\n\s*\2\b)"
)
_BASIC_AUTH_RE = re.compile(r"(?i)(\bBasic\s+)[A-Za-z0-9+/]{8,}={0,2}")


def approx_tokens(text: str) -> int:
    """Estimate tokens without a tokenizer dependency (errs on the high side)."""
    return math.ceil(len(text.encode("utf-8")) / _BYTES_PER_TOKEN)


def _scrub_body(text: str) -> tuple[str, int]:
    total = 0
    for regex in _LITERAL_SECRET_RES:
        text, count = regex.subn(r"\1\2[REDACTED_SECRET]\2", text)
        total += count
    text, count = _HEREDOC_SECRET_RE.subn(r"\1[REDACTED_SECRET]\4", text)
    total += count
    text, count = _BASIC_AUTH_RE.subn(r"\1[REDACTED_SECRET]", text)
    total += count
    text, count = scrub_text(text)
    return text, total + count


def _cut_to_budget(text: str, budget: int) -> tuple[str, bool]:
    if approx_tokens(text) <= budget:
        return text, False
    limit = int(budget * _BYTES_PER_TOKEN)
    head = text.encode("utf-8")[:limit].decode("utf-8", errors="ignore")
    if "\n" in head:
        head = head.rsplit("\n", 1)[0]
    return head, True


def _read_node_body(
    store: BrainStore, project_id: str, root: Path, node: dict[str, Any], budget: int
) -> dict[str, Any]:
    path = (root / node["rel_path"]).resolve()
    if not path.is_relative_to(root):
        return {"error": "outside_project_root"}
    try:
        raw = path.read_bytes()
    except OSError:
        return {"error": "file_not_readable"}

    file_row = store.conn.execute(
        "SELECT content_hash FROM nodes WHERE project_id = ? AND kind = 'file' AND rel_path = ?",
        (project_id, node["rel_path"]),
    ).fetchone()
    start, end = int(node["start_line"]), int(node["end_line"])
    stale = file_row is None or file_row["content_hash"] != _sha256_bytes(raw)
    lines = raw.decode("utf-8", errors="replace").split("\n")
    if stale and node["kind"] == "file":
        end = len(lines)
    elif stale:
        # The file changed after indexing: locate the symbol again instead of returning wrong lines.
        parsed = GraphIndexer(store).parse_file(root, path)
        match = next(
            (s for s in (parsed.symbols if parsed else []) if s.qualname == node["qualname"]), None
        )
        if match is None:
            return {"error": "stale_index", "hint": "Run brain_index, then query again."}
        start, end = match.start_line, match.end_line

    text = "\n".join(line.rstrip("\r") for line in lines[max(0, start - 1) : end])
    text, redactions = _scrub_body(text)
    text, truncated = _cut_to_budget(text, budget)
    out: dict[str, Any] = {
        "start_line": start,
        "end_line": end,
        "approx_tokens": approx_tokens(text),
        "truncated": truncated,
        "text": text,
    }
    if stale:
        out["stale_index"] = True
    if redactions:
        out["redactions"] = redactions
    return out


def query_graph_local(
    store: BrainStore,
    project_id: str,
    target: str,
    *,
    mode: str = "impact",
    depth: int = 2,
    include_body: bool = False,
    max_tokens: int = DEFAULT_BODY_TOKENS,
) -> dict[str, Any]:
    """`query_graph` plus optional source text; `max_tokens` caps the text of all matches together."""
    result = store.query_graph(project_id, target, mode=mode, depth=depth)
    if not include_body or not result["matched"]:
        return result

    root_value = store.get_local_meta(project_root_key(project_id))
    if not root_value or not Path(root_value).is_dir():
        result["body_error"] = "project_root_unknown: run brain_index on this computer first"
        return result
    root = Path(root_value).resolve()

    remaining = max(MIN_BODY_TOKENS, min(int(max_tokens), MAX_BODY_TOKENS))
    nodes = store.resolve_target_nodes(project_id, target)[: len(result["matched"])]
    if nodes[0]["kind"] == "file":
        nodes = nodes[:1]  # the file text already contains its symbols
    seen: set[tuple[str, int, int]] = set()
    for node, item in zip(nodes, result["matched"]):
        span = (node["rel_path"], node["start_line"], node["end_line"])
        if not node["rel_path"] or not node["start_line"] or span in seen:
            continue
        seen.add(span)
        if remaining < MIN_BODY_TOKENS:
            item["local_body"] = {"error": "max_tokens_reached"}
            continue
        body = _read_node_body(store, project_id, root, node, remaining)
        remaining -= body.get("approx_tokens", 0)
        item["local_body"] = body
    return result
