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

MAX_BODY_BYTES = 16 * 1024 * 1024  # 16 MiB safety cap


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
            "/api/v1/whoami": {
                "get": {
                    "operationId": "getAuthenticatedTenantProfile",
                    "summary": "Return authenticated agent identity, isolated tenant space ID, and quota usage.",
                    "responses": {"200": {"description": "Tenant and agent profile"}},
                }
            },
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
    tenant_id: str = "default"
    db_path: Path | None = None
    status: str = "active"
    max_projects: int = 0
    max_nodes: int = 0


_TENANT_SLUG_RE_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789_-")


def is_valid_tenant_slug(slug: str) -> bool:
    """Ensure tenant_id is a safe lowercase filename slug (prevents path traversal)."""
    if not slug or len(slug) < 2 or len(slug) > 40 or slug == "default":
        return False
    if slug[0] in ("-", "_"):
        return False
    return all(ch in _TENANT_SLUG_RE_CHARS for ch in slug)


class TenantRegistryStore:
    """Hot-reloading SHA-256 token registry for physically isolated VPS tenant spaces."""

    def __init__(self, base_data_dir: Path, registry_path: Path | None = None) -> None:
        self.tenants_dir = base_data_dir / "tenants"
        self.registry_path = registry_path or (self.tenants_dir / "registry.json")
        self._cached_mtime: float = -1.0
        self._cached_entries: list[tuple[str, AgentPrincipal]] = []

    def _reload_if_needed(self) -> list[tuple[str, AgentPrincipal]]:
        if not self.registry_path.is_file():
            self._cached_mtime = -1.0
            self._cached_entries = []
            return self._cached_entries
        try:
            mtime = self.registry_path.stat().st_mtime
        except OSError:
            return self._cached_entries
        if mtime == self._cached_mtime:
            return self._cached_entries

        try:
            raw = json.loads(self.registry_path.read_text(encoding="utf-8"))
        except Exception:
            return self._cached_entries

        entries: list[tuple[str, AgentPrincipal]] = []
        tenants_map = raw.get("tenants") or {}
        if isinstance(tenants_map, dict):
            for tid, meta in tenants_map.items():
                if not isinstance(meta, dict) or not is_valid_tenant_slug(str(tid)):
                    continue
                status = str(meta.get("status") or "active")
                max_proj = int(meta.get("max_projects") or 0)
                max_nodes = int(meta.get("max_nodes") or 0)
                t_db = self.tenants_dir / f"{tid}.db"
                for tok_item in meta.get("tokens") or []:
                    if not isinstance(tok_item, dict):
                        continue
                    tok_hash = str(tok_item.get("token_sha256") or "").strip().lower()
                    aid = str(tok_item.get("agent_id") or f"{tid}-agent").strip()
                    writable = bool(tok_item.get("can_write", False))
                    if len(tok_hash) == 64:
                        entries.append(
                            (
                                tok_hash,
                                AgentPrincipal(
                                    agent_id=aid,
                                    can_write=writable,
                                    tenant_id=str(tid),
                                    db_path=t_db,
                                    status=status,
                                    max_projects=max_proj,
                                    max_nodes=max_nodes,
                                ),
                            )
                        )
        self._cached_mtime = mtime
        self._cached_entries = entries
        return self._cached_entries

    def authenticate_token(self, candidate: str) -> AgentPrincipal | None:
        entries = self._reload_if_needed()
        if not entries:
            return None
        cand_hash = hashlib.sha256(candidate.encode("utf-8")).hexdigest().lower()
        matched: AgentPrincipal | None = None
        for known_hash, principal in entries:
            if hmac.compare_digest(known_hash, cand_hash):
                matched = principal
        return matched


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
    tenant_store: TenantRegistryStore | None = None,
) -> AgentPrincipal | None:
    """Verify `Authorization: Bearer <token>` against owner env tokens and isolated tenant spaces."""
    if not auth_header or not auth_header.lower().startswith("bearer "):
        return None
    candidate = auth_header[7:].strip()
    if not candidate:
        return None
    matched: AgentPrincipal | None = None
    for known_tok, principal in registry.items():
        if hmac.compare_digest(known_tok.encode("utf-8"), candidate.encode("utf-8")):
            matched = principal
    if matched is not None:
        return matched
    if tenant_store is not None:
        return tenant_store.authenticate_token(candidate)
    return None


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
    skeleton_removed = 0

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
            snapshot_ids: set[str] = set()
            for n in payload.get("nodes") or []:
                if not isinstance(n, dict):
                    continue
                node_id = store.upsert_node(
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
                snapshot_ids.add(node_id)
                skeleton_nodes += 1
            # A snapshot is the whole code graph, so it replaces the old one in this transaction.
            # A delta has no nodes, and an empty snapshot is not proof that the code is gone.
            if ptype == "graph_skeleton_snapshot" and snapshot_ids:
                skeleton_removed += store.prune_structural_nodes(pid, snapshot_ids)
                store.delete_structural_edges(pid)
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
        "skeleton_nodes_removed": skeleton_removed,
    }


class HubHTTPServer(ThreadingHTTPServer):
    """Threaded HTTP server carrying Hub database path, owner auth, and isolated tenant spaces."""

    def __init__(
        self,
        server_address: tuple[str, int],
        db_path: Path,
        token_registry: dict[str, AgentPrincipal],
        github_webhook_secret: str = "",
        tenants_registry_path: Path | None = None,
    ) -> None:
        super().__init__(server_address, HubRequestHandler)
        self.db_path = db_path
        self.token_registry = token_registry
        self.github_webhook_secret = github_webhook_secret
        self.tenant_store = TenantRegistryStore(db_path.parent, tenants_registry_path)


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
            self.server.tenant_store,
        )
        if principal is None:
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
            return None
        if principal.status != "active":
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"error": "tenant_suspended", "tenant_id": principal.tenant_id},
            )
            return None
        if write and not principal.can_write:
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"error": "forbidden_read_only_agent", "agent_id": principal.agent_id},
            )
            return None
        return principal

    def _resolve_db_path(self, principal: AgentPrincipal) -> Path:
        if principal.db_path is not None:
            principal.db_path.parent.mkdir(parents=True, exist_ok=True)
            return principal.db_path
        return self.server.db_path

    def _check_tenant_quota(
        self,
        store: BrainStore,
        principal: AgentPrincipal,
        *,
        incoming_projects: set[str],
        incoming_nodes: int = 0,
        replaced_projects: set[str] | None = None,
    ) -> dict[str, Any] | None:
        if principal.max_projects > 0 and incoming_projects:
            existing = {
                r["project_id"]
                for r in store.conn.execute("SELECT project_id FROM projects").fetchall()
            }
            total_projects = len(existing | incoming_projects)
            if total_projects > principal.max_projects:
                return {
                    "error": "tenant_project_quota_exceeded",
                    "tenant_id": principal.tenant_id,
                    "max_projects": principal.max_projects,
                    "requested_total_projects": total_projects,
                }
        if principal.max_nodes > 0 and incoming_nodes > 0:
            cur_nodes = int(store.conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0])
            # A snapshot replaces the old code graph of its project, so do not count both.
            replaced_nodes = store.count_structural_nodes(replaced_projects or set())
            total_nodes = cur_nodes - replaced_nodes + incoming_nodes
            if total_nodes > principal.max_nodes:
                return {
                    "error": "tenant_node_quota_exceeded",
                    "tenant_id": principal.tenant_id,
                    "max_nodes": principal.max_nodes,
                    "current_nodes": cur_nodes,
                    "requested_total_nodes": total_nodes,
                }
        return None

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
        with BrainStore(self._resolve_db_path(principal)) as store:
            if parts == ["api", "v1", "whoami"]:
                p_cnt = int(store.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0])
                n_cnt = int(store.conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0])
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "tenant_id": principal.tenant_id,
                        "agent_id": principal.agent_id,
                        "can_write": principal.can_write,
                        "status": principal.status,
                        "max_projects": principal.max_projects,
                        "max_nodes": principal.max_nodes,
                        "current_projects": p_cnt,
                        "current_nodes": n_cnt,
                    },
                )
                return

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
        with BrainStore(self._resolve_db_path(principal)) as store:
            if path == "/api/v1/sync/push":
                items = body.get("items")
                if not isinstance(items, list):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "items_list_required"})
                    return
                inc_projects = {
                    str(it.get("project_id") or "").strip()
                    for it in items
                    if isinstance(it, dict) and str(it.get("project_id") or "").strip()
                }
                inc_nodes = sum(
                    len((it.get("payload") or {}).get("nodes") or [])
                    for it in items
                    if isinstance(it, dict) and isinstance(it.get("payload"), dict)
                )
                replaced = {
                    str(it.get("project_id") or "").strip()
                    for it in items
                    if isinstance(it, dict)
                    and it.get("payload_type") == "graph_skeleton_snapshot"
                    and isinstance(it.get("payload"), dict)
                    and any(isinstance(n, dict) for n in it["payload"].get("nodes") or [])
                }
                q_err = self._check_tenant_quota(
                    store,
                    principal,
                    incoming_projects=inc_projects,
                    incoming_nodes=inc_nodes,
                    replaced_projects=replaced,
                )
                if q_err is not None:
                    self._send_json(HTTPStatus.FORBIDDEN, q_err)
                    return
                res = ingest_sync_batch(
                    store, items, authenticated_agent=principal.agent_id
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if len(parts) == 4 and parts[:3] == ["api", "v1", "leases"]:
                pid = parts[3]
                q_err = self._check_tenant_quota(store, principal, incoming_projects={pid})
                if q_err is not None:
                    self._send_json(HTTPStatus.FORBIDDEN, q_err)
                    return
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
                q_err = self._check_tenant_quota(store, principal, incoming_projects={pid})
                if q_err is not None:
                    self._send_json(HTTPStatus.FORBIDDEN, q_err)
                    return
                try:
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
                except ValueError as exc:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "invalid_request", "detail": str(exc)},
                    )
                    return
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
    tenants_registry_path: str | Path | None = None,
) -> HubHTTPServer:
    """Instantiate a ready-to-serve `HubHTTPServer`."""
    resolved_db = Path(db_path)
    t_reg_env = os.environ.get("COREMEMORY_TENANTS_REGISTRY", "").strip()
    resolved_t_reg = (
        Path(tenants_registry_path)
        if tenants_registry_path is not None
        else (Path(t_reg_env) if t_reg_env else None)
    )
    registry = parse_token_registry(writer_tokens, reader_tokens)
    has_tenants = (resolved_t_reg or (resolved_db.parent / "tenants" / "registry.json")).is_file()
    if not registry and not has_tenants:
        raise ValueError(
            "Refusing to start CoreMemory Hub without authentication tokens. "
            "Set COREMEMORY_WRITER_TOKENS / COREMEMORY_READER_TOKENS or create a tenant via tools/tenant_admin.py."
        )
    gh_secret = (
        github_webhook_secret
        if github_webhook_secret is not None
        else os.environ.get("COREMEMORY_GITHUB_WEBHOOK_SECRET", "")
    )
    return HubHTTPServer((host, port), resolved_db, registry, gh_secret, resolved_t_reg)
