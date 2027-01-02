"""CoreMemory Hybrid VPS Hub HTTP API Server (`memory.pehlivancore.com`).

Lightweight, concurrent HTTP server binding to `127.0.0.1:3015` by default
(avoiding VPS ports 3010/3011). Enforces per-agent Bearer token authentication
with read-only (`hermes-observer`) vs read-write (`antigravity`, `claude-code`,
`codex`, `hermes-worker`) role separation, idempotent sync ingestion, second-pass
secret scrubbing, and HMAC-verified GitHub webhook handling.

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import tempfile
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .meta import metadata_dict
from .scrubber import scrub_payload
from .store import BrainStore
from .visualizer import export_brain_html

MAX_BODY_BYTES = 4 * 1024 * 1024  # 4 MiB safety cap


def build_openapi_spec(public_url: str = "https://memory.pehlivancore.com") -> dict[str, Any]:
    """Build an OpenAPI 3.1.0 schema compatible with ChatGPT Custom GPT Actions."""
    meta = metadata_dict()
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "CoreMemory Hybrid Software Brain API",
            "version": meta["version"],
            "description": (
                "Self-hosted multi-agent engineering memory, zero-token Tree-sitter code "
                "skeleton graph, and commit-bound security guardrails by Hüseyin Pehlivan "
                "(Pehlivan Core — pehlivancore.com | huseyinpehlivan.com)."
            ),
            "license": {"name": "MIT", "url": "https://opensource.org/licenses/MIT"},
        },
        "servers": [{"url": public_url}],
        "components": {
            "securitySchemes": {
                "BearerAuth": {"type": "http", "scheme": "bearer"},
            }
        },
        "security": [{"BearerAuth": []}],
        "paths": {
            "/api/v1/projects": {
                "get": {
                    "operationId": "listProjects",
                    "summary": "List all indexed projects in the CoreMemory brain.",
                    "responses": {"200": {"description": "Registered projects list"}},
                }
            },
            "/api/v1/brief/{project_id}": {
                "get": {
                    "operationId": "getProjectBrief",
                    "summary": "Get compact session handoff brief, stale commit status, and active security guards.",
                    "parameters": [
                        {"name": "project_id", "in": "path", "required": True, "schema": {"type": "string"}},
                        {"name": "branch", "in": "query", "required": False, "schema": {"type": "string", "default": "main"}},
                        {"name": "commit", "in": "query", "required": False, "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "Project handoff brief"}},
                }
            },
            "/api/v1/graph/{project_id}": {
                "get": {
                    "operationId": "queryCodeGraph",
                    "summary": "Inspect symbol line slices, blast-radius callers, and attached security guardrails.",
                    "parameters": [
                        {"name": "project_id", "in": "path", "required": True, "schema": {"type": "string"}},
                        {"name": "target", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "mode", "in": "query", "required": False, "schema": {"type": "string", "default": "impact"}},
                        {"name": "depth", "in": "query", "required": False, "schema": {"type": "integer", "default": 2}},
                    ],
                    "responses": {"200": {"description": "Graph neighborhood and blast radius"}},
                }
            },
            "/api/v1/recall/{project_id}": {
                "get": {
                    "operationId": "recallMemory",
                    "summary": "Search architectural decisions, solved errors, security notes, and symbols.",
                    "parameters": [
                        {"name": "project_id", "in": "path", "required": True, "schema": {"type": "string"}},
                        {"name": "q", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "kind", "in": "query", "required": False, "schema": {"type": "string", "default": "all"}},
                    ],
                    "responses": {"200": {"description": "Matching memory records"}},
                }
            },
            "/api/v1/security/delta/{project_id}": {
                "get": {
                    "operationId": "getSecurityDelta",
                    "summary": "List only unscanned or modified functions since the last security scan.",
                    "parameters": [
                        {"name": "project_id", "in": "path", "required": True, "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "Incremental security scan targets"}},
                }
            },
            "/api/v1/record/{project_id}": {
                "post": {
                    "operationId": "recordProjectMemory",
                    "summary": "Record a new handoff, architectural decision, solved error, or task (requires writer token).",
                    "parameters": [
                        {"name": "project_id", "in": "path", "required": True, "schema": {"type": "string"}},
                    ],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["event_type", "title", "summary"],
                                    "properties": {
                                        "event_type": {"type": "string", "enum": ["handoff", "decision", "error", "task"]},
                                        "title": {"type": "string"},
                                        "summary": {"type": "string"},
                                        "branch": {"type": "string", "default": "main"},
                                        "commit_ref": {"type": "string"},
                                        "next_step": {"type": "string"},
                                        "verification_status": {"type": "string", "enum": ["passed", "failed", "not_run"]},
                                        "touched_targets": {"type": "array", "items": {"type": "string"}},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "Recorded memory event"}},
                }
            },
        },
    }


@dataclass(frozen=True)
class AgentPrincipal:
    agent_id: str
    can_write: bool


def parse_token_registry(
    writer_spec: str | None = None,
    reader_spec: str | None = None,
) -> dict[str, AgentPrincipal]:
    """Parse `agent:token,agent2:token2` specifications into a lookup table."""
    w_raw = writer_spec if writer_spec is not None else os.environ.get("COREMEMORY_WRITER_TOKENS", "")
    r_raw = reader_spec if reader_spec is not None else os.environ.get("COREMEMORY_READER_TOKENS", "")
    registry: dict[str, AgentPrincipal] = {}

    def _consume(raw: str, writable: bool, default_prefix: str) -> None:
        for idx, entry in enumerate(raw.split(","), start=1):
            piece = entry.strip()
            if not piece:
                continue
            if ":" in piece:
                aid, tok = piece.split(":", 1)
                aid, tok = aid.strip(), tok.strip()
            else:
                aid, tok = f"{default_prefix}-{idx}", piece
            if tok:
                registry[tok] = AgentPrincipal(agent_id=aid or default_prefix, can_write=writable)

    _consume(r_raw, writable=False, default_prefix="observer")
    _consume(w_raw, writable=True, default_prefix="writer")
    return registry


def authenticate_bearer(
    auth_header: str,
    registry: dict[str, AgentPrincipal],
) -> AgentPrincipal | None:
    """Verify `Authorization: Bearer <token>` in constant time."""
    if not auth_header or not auth_header.lower().startswith("bearer "):
        return None
    candidate = auth_header[7:].strip()
    if not candidate:
        return None
    matched: AgentPrincipal | None = None
    for known_tok, principal in registry.items():
        if hmac.compare_digest(known_tok.encode("utf-8"), candidate.encode("utf-8")):
            matched = principal
    return matched


def ingest_sync_batch(
    store: BrainStore,
    items: list[dict[str, Any]],
    *,
    authenticated_agent: str,
) -> dict[str, Any]:
    """Idempotently ingest sanitized sync_outbox payloads and skeleton graphs into Hub DB."""
    accepted = 0
    duplicates = 0
    skeleton_nodes = 0
    skeleton_edges = 0

    for raw_item in items:
        clean_item, _ = scrub_payload(raw_item, strip_local_only=True)
        ptype = str(clean_item.get("payload_type", ""))
        pid = str(clean_item.get("project_id", "")).strip()
        payload = clean_item.get("payload") or {}
        if not pid or not isinstance(payload, dict):
            continue

        store.ensure_project(pid)

        if ptype.startswith("memory_"):
            res = store.record_event(
                pid,
                event_type=str(payload.get("event_type", "handoff")),
                title=str(payload.get("title", "Synced event")),
                summary=str(payload.get("summary", "")),
                branch=str(payload.get("branch", "main")),
                commit_ref=str(payload.get("commit_ref", "")),
                working_tree_hash=str(payload.get("working_tree_hash", "")),
                agent_id=str(payload.get("agent_id") or authenticated_agent),
                next_step=str(payload.get("next_step", "")),
                verification_status=str(payload.get("verification_status", "not_run")),
                event_id=str(payload.get("event_id", "")) or None,
                supersedes_id=str(payload.get("supersedes_id", "")),
                touched_targets=list(payload.get("touched_targets") or []),
            )
            if res["status"] == "duplicate_ignored":
                duplicates += 1
            else:
                accepted += 1

        elif ptype == "security_scan":
            res = store.record_security_scan(
                pid,
                rel_path=str(payload.get("rel_path", "")),
                symbol_name=str(payload.get("symbol_name", "")),
                scanned_commit=str(payload.get("scanned_commit", "")),
                target_hash=str(payload.get("target_hash", "")),
                scanner=str(payload.get("scanner", authenticated_agent)),
                severity=str(payload.get("severity", "info")),
                status=str(payload.get("status", "guard")),
                guard_rule=str(payload.get("guard_rule", "")),
                public_note=str(payload.get("public_note", "")),
                local_exploit_detail="",  # Never accepted or stored on remote VPS Hub
                scan_id=str(payload.get("scan_id", "")) or None,
            )
            if res["status"] == "duplicate_ignored":
                duplicates += 1
            else:
                accepted += 1

        elif ptype == "work_lease":
            store.manage_lease(
                pid,
                branch=str(payload.get("branch", "main")),
                agent_id=str(payload.get("agent_id") or authenticated_agent),
                target_scope=str(payload.get("target_scope", "/")),
                action="acquire",
                note=str(payload.get("note", "")),
                ttl_minutes=20,
            )
            accepted += 1

        elif ptype in ("graph_skeleton_snapshot", "graph_skeleton_delta"):
            commit_ref = str(payload.get("commit_ref", ""))
            if commit_ref:
                store.ensure_project(pid, last_indexed_commit=commit_ref)
            for deleted_rel in payload.get("deleted_files") or []:
                store.delete_file_subgraph(pid, str(deleted_rel))
            for n in payload.get("nodes") or []:
                if not isinstance(n, dict):
                    continue
                store.upsert_node(
                    pid,
                    kind=str(n.get("kind", "symbol")),
                    qualname=str(n.get("qualname", "")),
                    rel_path=str(n.get("rel_path", "")),
                    signature=str(n.get("signature", "")),
                    start_line=int(n.get("start_line", 0)),
                    end_line=int(n.get("end_line", 0)),
                    content_hash=str(n.get("content_hash", "")),
                    language=str(n.get("language", "")),
                    node_id=str(n.get("node_id", "")) or None,
                    commit=False,
                )
                skeleton_nodes += 1
            for e in payload.get("edges") or []:
                if not isinstance(e, dict):
                    continue
                store.upsert_edge(
                    pid,
                    str(e.get("src_id", "")),
                    str(e.get("dst_id", "")),
                    str(e.get("relation", "CALLS")),
                    commit=False,
                )
                skeleton_edges += 1
            store.conn.commit()
            accepted += 1

    return {
        "status": "ok",
        "accepted": accepted,
        "duplicates_ignored": duplicates,
        "skeleton_nodes_upserted": skeleton_nodes,
        "skeleton_edges_upserted": skeleton_edges,
    }


class HubHTTPServer(ThreadingHTTPServer):
    """Threaded HTTP server carrying Hub database path and auth configuration."""

    def __init__(
        self,
        server_address: tuple[str, int],
        db_path: Path,
        token_registry: dict[str, AgentPrincipal],
        github_webhook_secret: str = "",
    ) -> None:
        super().__init__(server_address, HubRequestHandler)
        self.db_path = db_path
        self.token_registry = token_registry
        self.github_webhook_secret = github_webhook_secret


class HubRequestHandler(BaseHTTPRequestHandler):
    """REST & Webhook handler for CoreMemory Hybrid VPS Hub."""

    server: HubHTTPServer  # type: ignore[assignment]

    def log_message(self, fmt: str, *args: Any) -> None:
        # Suppress noisy access logs containing query strings in tests/stdio
        return

    def _send_json(self, status: int, data: Any) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def _send_html(self, status: int, body: str) -> None:
        raw = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def _read_body(self) -> bytes | None:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length < 0 or length > MAX_BODY_BYTES:
            self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "payload_too_large"})
            return None
        return self.rfile.read(length) if length > 0 else b"{}"

    def _require_auth(self, *, write: bool = False) -> AgentPrincipal | None:
        principal = authenticate_bearer(
            self.headers.get("Authorization", ""),
            self.server.token_registry,
        )
        if principal is None:
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
            return None
        if write and not principal.can_write:
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"error": "forbidden_read_only_agent", "agent_id": principal.agent_id},
            )
            return None
        return principal

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        qs = parse_qs(parsed.query)

        if path == "/healthz":
            self._send_json(
                HTTPStatus.OK,
                {"status": "healthy", "service": "corememory-hub", **metadata_dict()},
            )
            return

        if path == "/openapi.json":
            public_url = os.environ.get("COREMEMORY_HUB_URL", "https://memory.pehlivancore.com").strip()
            self._send_json(HTTPStatus.OK, build_openapi_spec(public_url or "https://memory.pehlivancore.com"))
            return

        principal = self._require_auth(write=False)
        if principal is None:
            return

        parts = [unquote(p) for p in path.strip("/").split("/") if p]
        with BrainStore(self.server.db_path) as store:
            if parts == ["api", "v1", "projects"]:
                rows = store.conn.execute(
                    """
                    SELECT p.project_id, p.display_name, p.last_indexed_commit, p.updated_at,
                           (SELECT COUNT(*) FROM nodes n WHERE n.project_id = p.project_id) AS node_count
                    FROM projects p
                    ORDER BY p.updated_at DESC
                    """
                ).fetchall()
                self._send_json(HTTPStatus.OK, {"projects": [dict(r) for r in rows]})
                return

            if len(parts) == 4 and parts[:3] == ["api", "v1", "brief"]:
                pid = parts[3]
                branch = qs.get("branch", ["main"])[0]
                commit = qs.get("commit", [""])[0]
                self._send_json(
                    HTTPStatus.OK,
                    store.get_brief(
                        pid,
                        branch=branch,
                        current_commit=commit,
                        requesting_agent=principal.agent_id,
                    ),
                )
                return

            if len(parts) == 4 and parts[:3] == ["api", "v1", "graph"]:
                pid = parts[3]
                target = qs.get("target", [""])[0]
                mode = qs.get("mode", ["impact"])[0]
                depth = int(qs.get("depth", ["2"])[0])
                self._send_json(
                    HTTPStatus.OK,
                    store.query_graph(pid, target, mode=mode, depth=depth),
                )
                return

            if len(parts) == 4 and parts[:3] == ["api", "v1", "recall"]:
                pid = parts[3]
                q = qs.get("q", [""])[0]
                kind = qs.get("kind", ["all"])[0]
                limit = int(qs.get("limit", ["6"])[0])
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "project_id": pid,
                        "results": store.recall(pid, q, kind=kind, limit=limit),
                    },
                )
                return

            if len(parts) == 5 and parts[:4] == ["api", "v1", "security", "delta"]:
                self._send_json(HTTPStatus.OK, store.delta_security_targets(parts[4]))
                return

            if len(parts) == 2 and parts[0] == "map":
                pid = parts[1]
                with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as tmp:
                    tmp_path = Path(tmp.name)
                try:
                    export_brain_html(store, pid, tmp_path)
                    html_doc = tmp_path.read_text(encoding="utf-8")
                finally:
                    tmp_path.unlink(missing_ok=True)
                self._send_html(HTTPStatus.OK, html_doc)
                return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        raw_body = self._read_body()
        if raw_body is None:
            return

        # GitHub Webhook endpoint uses HMAC-SHA256 signature auth
        if path == "/api/v1/webhook/github":
            secret = self.server.github_webhook_secret
            if not secret:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "webhook_secret_not_configured"})
                return
            sig_header = self.headers.get("X-Hub-Signature-256", "")
            expected = "sha256=" + hmac.new(
                secret.encode("utf-8"), raw_body, hashlib.sha256
            ).hexdigest()
            if not sig_header or not hmac.compare_digest(expected, sig_header):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "invalid_github_signature"})
                return
            payload = json.loads(raw_body.decode("utf-8") or "{}")
            repo_info = payload.get("repository") or {}
            pid = str(repo_info.get("name") or "unknown-repo")
            ref = str(payload.get("ref") or "refs/heads/main")
            branch = ref.split("/")[-1]
            after_sha = str(payload.get("after") or "")[:12]
            head_commit = payload.get("head_commit") or {}
            msg = str(head_commit.get("message") or "GitHub push received").splitlines()[0][:140]

            with BrainStore(self.server.db_path) as store:
                store.ensure_project(
                    pid,
                    repo_url=str(repo_info.get("html_url") or ""),
                    last_indexed_commit=after_sha,
                )
                res = store.record_event(
                    pid,
                    event_type="task",
                    branch=branch,
                    commit_ref=after_sha,
                    agent_id="github-webhook",
                    event_id=f"gh-{pid}-{after_sha}" if after_sha else None,
                    title=f"GitHub push ({branch} @ {after_sha})",
                    summary=msg,
                )
            self._send_json(HTTPStatus.OK, {"status": "webhook_processed", "result": res})
            return

        principal = self._require_auth(write=True)
        if principal is None:
            return

        try:
            body = json.loads(raw_body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_json"})
            return

        parts = [unquote(p) for p in path.strip("/").split("/") if p]
        with BrainStore(self.server.db_path) as store:
            if path == "/api/v1/sync/push":
                items = body.get("items")
                if not isinstance(items, list):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "items_list_required"})
                    return
                res = ingest_sync_batch(
                    store, items, authenticated_agent=principal.agent_id
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if len(parts) == 4 and parts[:3] == ["api", "v1", "leases"]:
                pid = parts[3]
                res = store.manage_lease(
                    pid,
                    branch=str(body.get("branch", "main")),
                    agent_id=principal.agent_id,
                    target_scope=str(body.get("target_scope", "/")),
                    action=str(body.get("action", "acquire")),
                    note=str(body.get("note", "")),
                    ttl_minutes=int(body.get("ttl_minutes", 30)),
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if len(parts) == 4 and parts[:3] == ["api", "v1", "record"]:
                pid = parts[3]
                res = store.record_event(
                    pid,
                    event_type=str(body.get("event_type", "decision")),
                    title=str(body.get("title", "")),
                    summary=str(body.get("summary", "")),
                    branch=str(body.get("branch", "main")),
                    commit_ref=str(body.get("commit_ref", "")),
                    agent_id=principal.agent_id,
                    next_step=str(body.get("next_step", "")),
                    verification_status=str(body.get("verification_status", "not_run")),
                    event_id=str(body.get("event_id", "")) or None,
                    supersedes_id=str(body.get("supersedes_id", "")),
                    touched_targets=list(body.get("touched_targets") or []),
                )
                self._send_json(HTTPStatus.OK, res)
                return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})


def create_hub_server(
    *,
    host: str = "127.0.0.1",
    port: int = 3015,
    db_path: str | Path,
    writer_tokens: str | None = None,
    reader_tokens: str | None = None,
    github_webhook_secret: str | None = None,
) -> HubHTTPServer:
    """Instantiate a ready-to-serve `HubHTTPServer`."""
    registry = parse_token_registry(writer_tokens, reader_tokens)
    if not registry:
        raise ValueError(
            "Refusing to start CoreMemory Hub without authentication tokens. "
            "Set COREMEMORY_WRITER_TOKENS and/or COREMEMORY_READER_TOKENS."
        )
    gh_secret = (
        github_webhook_secret
        if github_webhook_secret is not None
        else os.environ.get("COREMEMORY_GITHUB_WEBHOOK_SECRET", "")
    )
    return HubHTTPServer((host, port), Path(db_path), registry, gh_secret)
