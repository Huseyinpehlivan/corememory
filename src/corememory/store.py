"""CoreMemory SQLite BrainStore engine.

Implements:
- Pillar 1: Structural code skeleton graph queries & blast-radius traversal
- Pillar 2: Bi-temporal multi-agent handoffs, decisions, errors & tasks
- Pillar 3: Commit-bound security scan notes, guardrails & delta re-scan audit
- Global/GitHub multi-agent concurrent work leases & sanitized VPS sync outbox

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .meta import attribution_line
from .schema import init_schema
from .scrubber import normalize_rel_path, scrub_payload, scrub_text

VALID_EVENT_TYPES = frozenset({"handoff", "decision", "error", "task"})
VALID_VERIFICATION = frozenset({"passed", "failed", "not_run"})
VALID_SEVERITIES = frozenset({"info", "low", "medium", "high", "critical"})
VALID_SECURITY_STATUS = frozenset({"clean", "open", "mitigated", "guard"})


# File-node signature mark: definitions are indexed, calls are not analysed.
SYMBOLS_ONLY_MARK = "symbols only"
MAX_RELATED_NODES = 20


def unindexed_key(project_id: str) -> str:
    """Key of the local-only count of source files in languages that are not indexed."""
    return f"unindexed:{project_id}"


def utc_now_iso() -> str:
    """Return current UTC timestamp in compact ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def make_node_id(project_id: str, kind: str, qualname: str) -> str:
    """Build a deterministic node identifier scoped to a project."""
    digest = hashlib.sha256(f"{project_id}:{kind}:{qualname}".encode("utf-8")).hexdigest()[:16]
    return f"{kind}:{digest}"


def _fts_query_sanitize(raw_query: str) -> str:
    """Turn arbitrary user input into a safe FTS5 OR token query."""
    tokens = re.findall(r"[A-Za-z0-9_./:-]{2,}", raw_query)
    if not tokens:
        return ""
    quoted = [f'"{tok.replace(chr(34), "")}"' for tok in tokens[:10]]
    return " OR ".join(quoted)


# Code graph only. Memory and security nodes, and their links, are never in these lists.
STRUCTURAL_KINDS = ("file", "symbol", "endpoint", "table", "doc")
STRUCTURAL_RELATIONS = ("DEFINES", "CALLS", "IMPORTS", "EXPOSES_ROUTE", "READS_TABLE", "TESTS")


class BrainStore:
    """Unified SQLite persistence and graph query engine for CoreMemory."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA busy_timeout = 30000")
        init_schema(self.conn)

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "BrainStore":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Project & FTS helpers
    # ------------------------------------------------------------------

    def ensure_project(
        self,
        project_id: str,
        *,
        display_name: str = "",
        repo_url: str = "",
        sync_policy: str = "skeleton_and_memory",
        last_indexed_commit: str = "",
    ) -> dict[str, Any]:
        """Register or update a project entry."""
        pid = project_id.strip()
        if not pid:
            raise ValueError("project_id cannot be empty")
        now = utc_now_iso()
        clean_url, _ = scrub_text(repo_url)
        existing = self.conn.execute(
            "SELECT * FROM projects WHERE project_id = ?", (pid,)
        ).fetchone()
        if existing is None:
            self.conn.execute(
                """
                INSERT INTO projects(
                    project_id, display_name, repo_url, sync_policy, last_indexed_commit, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    pid,
                    display_name or pid,
                    clean_url,
                    sync_policy,
                    last_indexed_commit,
                    now,
                ),
            )
        else:
            self.conn.execute(
                """
                UPDATE projects
                SET display_name = COALESCE(NULLIF(?, ''), display_name),
                    repo_url = COALESCE(NULLIF(?, ''), repo_url),
                    sync_policy = COALESCE(NULLIF(?, ''), sync_policy),
                    last_indexed_commit = COALESCE(NULLIF(?, ''), last_indexed_commit),
                    updated_at = ?
                WHERE project_id = ?
                """,
                (display_name, clean_url, sync_policy, last_indexed_commit, now, pid),
            )
        self.conn.commit()
        row = self.conn.execute("SELECT * FROM projects WHERE project_id = ?", (pid,)).fetchone()
        return dict(row)

    def get_local_meta(self, key: str) -> str:
        """Read a value that stays on this computer (`schema_meta` is never synced)."""
        row = self.conn.execute("SELECT value FROM schema_meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else ""

    def set_local_meta(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO schema_meta(key, value) VALUES (?, ?)", (key, value)
        )

    def _upsert_fts(
        self,
        entry_id: str,
        project_id: str,
        entry_kind: str,
        title: str,
        body: str,
        tags: str = "",
    ) -> None:
        self.conn.execute("DELETE FROM memory_fts WHERE entry_id = ?", (entry_id,))
        self.conn.execute(
            """
            INSERT INTO memory_fts(entry_id, project_id, entry_kind, title, body, tags)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (entry_id, project_id, entry_kind, title, body, tags),
        )

    def _enqueue_outbox(
        self,
        event_key: str,
        project_id: str,
        payload_type: str,
        payload: dict[str, Any],
    ) -> None:
        sanitized, _ = scrub_payload(payload, strip_local_only=True)
        self.conn.execute(
            """
            INSERT OR IGNORE INTO sync_outbox(
                event_key, project_id, payload_type, sanitized_payload_json, sync_state, created_at
            ) VALUES (?, ?, ?, ?, 'pending', ?)
            """,
            (
                event_key,
                project_id,
                payload_type,
                json.dumps(sanitized, ensure_ascii=False, sort_keys=True),
                utc_now_iso(),
            ),
        )

    # ------------------------------------------------------------------
    # Graph nodes & edges (Pillar 1)
    # ------------------------------------------------------------------

    def upsert_node(
        self,
        project_id: str,
        *,
        kind: str,
        qualname: str,
        rel_path: str = "",
        signature: str = "",
        start_line: int = 0,
        end_line: int = 0,
        content_hash: str = "",
        language: str = "",
        meta: dict[str, Any] | None = None,
        node_id: str | None = None,
        commit: bool = True,
    ) -> str:
        """Create or update a structural or memory node in the graph."""
        clean_path = normalize_rel_path(rel_path) if rel_path else ""
        clean_sig, _ = scrub_text(signature)
        clean_qual, _ = scrub_text(qualname)
        clean_meta, _ = scrub_payload(meta or {}, strip_local_only=True)
        nid = node_id or make_node_id(project_id, kind, clean_qual)
        now = utc_now_iso()
        self.conn.execute(
            """
            INSERT INTO nodes(
                node_id, project_id, kind, qualname, rel_path, signature,
                start_line, end_line, content_hash, language, meta_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(node_id) DO UPDATE SET
                qualname = excluded.qualname,
                rel_path = excluded.rel_path,
                signature = excluded.signature,
                start_line = excluded.start_line,
                end_line = excluded.end_line,
                content_hash = excluded.content_hash,
                language = excluded.language,
                meta_json = excluded.meta_json,
                updated_at = excluded.updated_at
            """,
            (
                nid,
                project_id,
                kind,
                clean_qual,
                clean_path,
                clean_sig,
                int(start_line),
                int(end_line),
                content_hash,
                language,
                json.dumps(clean_meta, ensure_ascii=False),
                now,
            ),
        )
        if kind in {"file", "symbol", "endpoint", "table", "doc"}:
            self._upsert_fts(
                nid,
                project_id,
                kind,
                clean_qual,
                f"{clean_sig} {clean_path}",
                language,
            )
        if commit:
            self.conn.commit()
        return nid

    def upsert_edge(
        self,
        project_id: str,
        src_id: str,
        dst_id: str,
        relation: str,
        *,
        weight: float = 1.0,
        meta: dict[str, Any] | None = None,
        commit: bool = True,
    ) -> None:
        """Create or update a typed directed edge between two nodes."""
        if src_id == dst_id:
            return
        clean_meta, _ = scrub_payload(meta or {}, strip_local_only=True)
        self.conn.execute(
            """
            INSERT INTO edges(project_id, src_id, dst_id, relation, weight, meta_json)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(project_id, src_id, dst_id, relation) DO UPDATE SET
                weight = excluded.weight,
                meta_json = excluded.meta_json
            """,
            (
                project_id,
                src_id,
                dst_id,
                relation,
                float(weight),
                json.dumps(clean_meta, ensure_ascii=False),
            ),
        )
        if commit:
            self.conn.commit()

    def bulk_upsert_skeleton(
        self,
        project_id: str,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, Any]],
        *,
        replace_snapshot: bool = False,
    ) -> tuple[int, int, int]:
        """Batch-upsert sanitized structural skeleton nodes and edges in one transaction.

        Returns `(nodes_upserted, edges_upserted, nodes_removed)`.
        Caller commits.
        """
        now = utc_now_iso()
        node_rows: list[tuple[Any, ...]] = []
        fts_ids: list[str] = []
        fts_rows: list[tuple[str, str, str, str, str, str]] = []
        snapshot_ids: set[str] = set()

        for n in nodes:
            if not isinstance(n, dict):
                continue
            kind = str(n.get("kind", "symbol"))
            qualname = str(n.get("qualname", ""))
            rel_path = normalize_rel_path(str(n.get("rel_path", ""))) if n.get("rel_path") else ""
            signature = str(n.get("signature", ""))
            start_line = int(n.get("start_line", 0) or 0)
            end_line = int(n.get("end_line", 0) or 0)
            content_hash = str(n.get("content_hash", ""))
            language = str(n.get("language", ""))
            meta = n.get("meta") if isinstance(n.get("meta"), dict) else {}
            nid = str(n.get("node_id", "")) or make_node_id(project_id, kind, qualname)
            snapshot_ids.add(nid)
            node_rows.append(
                (
                    nid,
                    project_id,
                    kind,
                    qualname,
                    rel_path,
                    signature,
                    start_line,
                    end_line,
                    content_hash,
                    language,
                    json.dumps(meta, ensure_ascii=False),
                    now,
                )
            )
            if kind in {"file", "symbol", "endpoint", "table", "doc"}:
                fts_ids.append(nid)
                fts_rows.append(
                    (nid, project_id, kind, qualname, f"{signature} {rel_path}", language)
                )

        if node_rows:
            self.conn.executemany(
                """
                INSERT INTO nodes(
                    node_id, project_id, kind, qualname, rel_path, signature,
                    start_line, end_line, content_hash, language, meta_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(node_id) DO UPDATE SET
                    qualname = excluded.qualname,
                    rel_path = excluded.rel_path,
                    signature = excluded.signature,
                    start_line = excluded.start_line,
                    end_line = excluded.end_line,
                    content_hash = excluded.content_hash,
                    language = excluded.language,
                    meta_json = excluded.meta_json,
                    updated_at = excluded.updated_at
                """,
                node_rows,
            )
        if fts_ids:
            self.conn.execute(
                "DELETE FROM memory_fts WHERE entry_id IN (SELECT value FROM json_each(?))",
                (json.dumps(fts_ids),),
            )
            self.conn.executemany(
                """
                INSERT INTO memory_fts(entry_id, project_id, entry_kind, title, body, tags)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                fts_rows,
            )

        removed = 0
        if replace_snapshot and snapshot_ids:
            removed = self.prune_structural_nodes(project_id, snapshot_ids)
            self.delete_structural_edges(project_id)

        edge_rows: list[tuple[Any, ...]] = []
        for e in edges:
            if not isinstance(e, dict):
                continue
            src_id = str(e.get("src_id", ""))
            dst_id = str(e.get("dst_id", ""))
            relation = str(e.get("relation", "CALLS"))
            if not src_id or not dst_id or src_id == dst_id:
                continue
            weight = float(e.get("weight", 1.0) or 1.0)
            meta = e.get("meta") if isinstance(e.get("meta"), dict) else {}
            edge_rows.append(
                (
                    project_id,
                    src_id,
                    dst_id,
                    relation,
                    weight,
                    json.dumps(meta, ensure_ascii=False),
                )
            )
        if edge_rows:
            self.conn.executemany(
                """
                INSERT INTO edges(project_id, src_id, dst_id, relation, weight, meta_json)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id, src_id, dst_id, relation) DO UPDATE SET
                    weight = excluded.weight,
                    meta_json = excluded.meta_json
                """,
                edge_rows,
            )

        return len(node_rows), len(edge_rows), removed

    def delete_file_subgraph(self, project_id: str, rel_path: str) -> None:
        """Remove structural nodes and structural edges originating from a modified/deleted file."""
        clean_path = normalize_rel_path(rel_path)
        structural_kinds = ("file", "symbol", "endpoint", "table", "doc")
        rows = self.conn.execute(
            f"""
            SELECT node_id FROM nodes
            WHERE project_id = ? AND rel_path = ? AND kind IN ({','.join('?' for _ in structural_kinds)})
            """,
            (project_id, clean_path, *structural_kinds),
        ).fetchall()
        node_ids = [r["node_id"] for r in rows]
        if not node_ids:
            return
        placeholders = ",".join("?" for _ in node_ids)
        self.conn.execute(
            f"""
            DELETE FROM edges
            WHERE project_id = ?
              AND relation IN ('DEFINES', 'CALLS', 'IMPORTS', 'EXPOSES_ROUTE', 'READS_TABLE', 'TESTS')
              AND (src_id IN ({placeholders}) OR dst_id IN ({placeholders}))
            """,
            (project_id, *node_ids, *node_ids),
        )
        self.conn.execute(
            f"DELETE FROM memory_fts WHERE entry_id IN ({placeholders})",
            node_ids,
        )
        self.conn.execute(
            f"DELETE FROM nodes WHERE project_id = ? AND node_id IN ({placeholders})",
            (project_id, *node_ids),
        )

    def delete_structural_edges(self, project_id: str) -> None:
        """Remove the code graph edges of a project. The caller commits."""
        self.conn.execute(
            f"""
            DELETE FROM edges
            WHERE project_id = ? AND relation IN ({','.join('?' for _ in STRUCTURAL_RELATIONS)})
            """,
            (project_id, *STRUCTURAL_RELATIONS),
        )

    def count_structural_nodes(self, project_ids: set[str]) -> int:
        """Count the code graph nodes of these projects."""
        row = self.conn.execute(
            f"""
            SELECT COUNT(*) FROM nodes
            WHERE project_id IN (SELECT value FROM json_each(?))
              AND kind IN ({','.join('?' for _ in STRUCTURAL_KINDS)})
            """,
            (json.dumps(sorted(project_ids)), *STRUCTURAL_KINDS),
        ).fetchone()
        return int(row[0])

    def prune_structural_nodes(self, project_id: str, keep_ids: set[str]) -> int:
        """Remove code graph nodes of a project that are not in `keep_ids`. The caller commits.

        Node ids are deterministic, so decision, error and security links stay in place and
        apply again if the same symbol returns.
        """
        stale = [
            r["node_id"]
            for r in self.conn.execute(
                f"""
                SELECT node_id FROM nodes
                WHERE project_id = ? AND kind IN ({','.join('?' for _ in STRUCTURAL_KINDS)})
                """,
                (project_id, *STRUCTURAL_KINDS),
            )
            if r["node_id"] not in keep_ids
        ]
        if stale:
            # One JSON parameter: a large project would exceed the SQLite variable limit.
            stale_json = json.dumps(stale)
            self.conn.execute(
                "DELETE FROM memory_fts WHERE entry_id IN (SELECT value FROM json_each(?))",
                (stale_json,),
            )
            self.conn.execute(
                """
                DELETE FROM nodes
                WHERE project_id = ? AND node_id IN (SELECT value FROM json_each(?))
                """,
                (project_id, stale_json),
            )
        return len(stale)

    def move_memory_links(self, project_id: str, old_id: str, new_id: str) -> None:
        """Attach decisions, errors and security guards of a renamed symbol to its new node."""
        self.conn.execute(
            """
            INSERT OR IGNORE INTO edges
                (project_id, src_id, dst_id, relation, weight, meta_json)
            SELECT project_id, src_id, ?, relation, weight, meta_json FROM edges
            WHERE project_id = ? AND dst_id = ?
              AND relation IN ('GUARDS', 'GOVERNS', 'OCCURRED_IN')
            """,
            (new_id, project_id, old_id),
        )
        self.conn.execute(
            "UPDATE security_scans SET target_node_id = ? WHERE project_id = ? AND target_node_id = ?",
            (new_id, project_id, old_id),
        )

    def resolve_target_nodes(self, project_id: str, target: str) -> list[dict[str, Any]]:
        """Find graph nodes matching node_id, exact qualname, rel_path, or symbol suffix."""
        q = target.strip()
        if not q:
            return []
        clean_q = normalize_rel_path(q)
        exact = self.conn.execute(
            """
            SELECT * FROM nodes
            WHERE project_id = ?
              AND (node_id = ? OR qualname = ? OR rel_path = ?)
            ORDER BY CASE WHEN kind = 'file' AND qualname = ? THEN 0 ELSE 1 END,
                     CASE kind WHEN 'symbol' THEN 0 WHEN 'endpoint' THEN 1 WHEN 'file' THEN 2 ELSE 3 END
            LIMIT 8
            """,
            (project_id, q, q, clean_q, clean_q),
        ).fetchall()
        if exact:
            return [dict(r) for r in exact]

        # An exact short name ("save", "Order.save", "lib/db.php") ranks before partial matches.
        suffix = re.sub(r"([\\%_])", r"\\\1", clean_q)
        fuzzy = self.conn.execute(
            """
            SELECT * FROM nodes
            WHERE project_id = ?
              AND (qualname LIKE ? OR rel_path LIKE ? OR signature LIKE ?)
            ORDER BY CASE WHEN qualname LIKE ? ESCAPE '\\' OR qualname LIKE ? ESCAPE '\\'
                            OR (kind = 'file' AND qualname LIKE ? ESCAPE '\\') THEN 0 ELSE 1 END,
                     CASE kind WHEN 'symbol' THEN 0 WHEN 'endpoint' THEN 1 WHEN 'file' THEN 2 ELSE 3 END,
                     qualname
            LIMIT 8
            """,
            (
                project_id,
                f"%{q}%",
                f"%{clean_q}%",
                f"%{q}%",
                f"%::{suffix}",
                f"%.{suffix}",
                f"%/{suffix}",
            ),
        ).fetchall()
        return [dict(r) for r in fuzzy]

    # ------------------------------------------------------------------
    # Bi-temporal Memory Events (Pillar 2)
    # ------------------------------------------------------------------

    def record_event(
        self,
        project_id: str,
        *,
        event_type: str,
        title: str,
        summary: str,
        branch: str = "main",
        commit_ref: str = "",
        working_tree_hash: str = "",
        agent_id: str = "agent",
        next_step: str = "",
        verification_status: str = "not_run",
        verification_cmd: str = "",
        event_id: str | None = None,
        supersedes_id: str = "",
        touched_targets: list[str] | None = None,
    ) -> dict[str, Any]:
        """Record an idempotent handoff, decision, error, or task event."""
        if event_type not in VALID_EVENT_TYPES:
            raise ValueError(f"Unsupported event_type '{event_type}'. Expected one of {sorted(VALID_EVENT_TYPES)}")
        if verification_status not in VALID_VERIFICATION:
            raise ValueError(
                f"Unsupported verification_status '{verification_status}'. Expected one of {sorted(VALID_VERIFICATION)}"
            )

        self.ensure_project(project_id)
        eid = (event_id or f"ev-{uuid.uuid4().hex[:12]}").strip()

        existing = self.conn.execute(
            "SELECT * FROM memory_events WHERE event_id = ?", (eid,)
        ).fetchone()
        if existing is not None:
            return {
                "status": "duplicate_ignored",
                "event_id": eid,
                "project_id": existing["project_id"],
                "event_type": existing["event_type"],
            }

        c_title, r1 = scrub_text(title)
        c_summary, r2 = scrub_text(summary)
        c_next, r3 = scrub_text(next_step)
        c_cmd, r4 = scrub_text(verification_cmd)
        cleaned_targets = [normalize_rel_path(t) for t in (touched_targets or []) if str(t).strip()]
        total_redactions = r1 + r2 + r3 + r4
        now = utc_now_iso()

        self.conn.execute(
            """
            INSERT INTO memory_events(
                event_id, project_id, branch, commit_ref, working_tree_hash,
                agent_id, event_type, title, summary, next_step,
                verification_status, verification_cmd, supersedes_id, superseded_by,
                status, touched_targets_json, redactions, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', 'active', ?, ?, ?)
            """,
            (
                eid,
                project_id,
                branch or "main",
                commit_ref,
                working_tree_hash,
                agent_id,
                event_type,
                c_title,
                c_summary,
                c_next,
                verification_status,
                c_cmd,
                supersedes_id,
                json.dumps(cleaned_targets, ensure_ascii=False),
                total_redactions,
                now,
            ),
        )

        event_node_id = self.upsert_node(
            project_id,
            kind=event_type,
            qualname=f"{event_type}:{eid}:{c_title}",
            signature=c_summary[:180],
            meta={
                "event_id": eid,
                "branch": branch or "main",
                "commit_ref": commit_ref,
                "agent_id": agent_id,
                "verification_status": verification_status,
            },
            node_id=f"{event_type}:{eid}",
            commit=False,
        )

        if supersedes_id:
            old_row = self.conn.execute(
                "SELECT event_id, event_type FROM memory_events WHERE event_id = ? AND project_id = ?",
                (supersedes_id, project_id),
            ).fetchone()
            if old_row is not None:
                self.conn.execute(
                    "UPDATE memory_events SET status = 'superseded', superseded_by = ? WHERE event_id = ?",
                    (eid, supersedes_id),
                )
                old_node_id = f"{old_row['event_type']}:{supersedes_id}"
                self.upsert_edge(
                    project_id,
                    event_node_id,
                    old_node_id,
                    "SUPERSEDES",
                    commit=False,
                )

        relation = {
            "decision": "GOVERNS",
            "error": "OCCURRED_IN",
            "handoff": "TOUCHED",
            "task": "TOUCHED",
        }[event_type]

        linked_nodes: list[str] = []
        for target in cleaned_targets:
            matches = self.resolve_target_nodes(project_id, target)
            for match in matches[:2]:
                self.upsert_edge(
                    project_id,
                    event_node_id,
                    match["node_id"],
                    relation,
                    commit=False,
                )
                linked_nodes.append(match["node_id"])

        self._upsert_fts(
            eid,
            project_id,
            event_type,
            c_title,
            f"{c_summary} {c_next}",
            f"{branch} {agent_id} {' '.join(cleaned_targets)}",
        )

        self._enqueue_outbox(
            event_key=f"event:{eid}",
            project_id=project_id,
            payload_type=f"memory_{event_type}",
            payload={
                "event_id": eid,
                "project_id": project_id,
                "branch": branch or "main",
                "commit_ref": commit_ref,
                "working_tree_hash": working_tree_hash,
                "agent_id": agent_id,
                "event_type": event_type,
                "title": c_title,
                "summary": c_summary,
                "next_step": c_next,
                "verification_status": verification_status,
                "supersedes_id": supersedes_id,
                "touched_targets": cleaned_targets,
                "created_at": now,
            },
        )

        self.conn.commit()
        return {
            "status": "recorded",
            "event_id": eid,
            "project_id": project_id,
            "event_type": event_type,
            "redactions": total_redactions,
            "linked_nodes": linked_nodes,
        }

    # ------------------------------------------------------------------
    # Security & Code Scan Memory (Pillar 3)
    # ------------------------------------------------------------------

    def record_security_scan(
        self,
        project_id: str,
        *,
        rel_path: str,
        symbol_name: str = "",
        scanned_commit: str = "",
        target_hash: str = "",
        scanner: str = "agent-audit",
        severity: str = "info",
        status: str = "guard",
        guard_rule: str = "",
        public_note: str = "",
        local_exploit_detail: str = "",
        scan_id: str | None = None,
    ) -> dict[str, Any]:
        """Record a commit-bound security scan note or guardrail attached to code graph nodes.

        `local_exploit_detail` is kept strictly in local SQLite and stripped from VPS sync payloads.
        """
        if severity not in VALID_SEVERITIES:
            raise ValueError(f"Unsupported severity '{severity}'. Expected one of {sorted(VALID_SEVERITIES)}")
        if status not in VALID_SECURITY_STATUS:
            raise ValueError(f"Unsupported status '{status}'. Expected one of {sorted(VALID_SECURITY_STATUS)}")

        self.ensure_project(project_id)
        sid = (scan_id or f"sec-{uuid.uuid4().hex[:10]}").strip()
        existing = self.conn.execute(
            "SELECT scan_id FROM security_scans WHERE scan_id = ?", (sid,)
        ).fetchone()
        if existing is not None:
            return {"status": "duplicate_ignored", "scan_id": sid, "project_id": project_id}

        clean_path = normalize_rel_path(rel_path)
        clean_guard, r1 = scrub_text(guard_rule)
        clean_note, r2 = scrub_text(public_note)
        now = utc_now_iso()

        target_query = f"{clean_path}::{symbol_name}" if symbol_name else clean_path
        matched_nodes = self.resolve_target_nodes(project_id, target_query)
        if not matched_nodes and symbol_name:
            matched_nodes = self.resolve_target_nodes(project_id, symbol_name)
        if not matched_nodes:
            matched_nodes = self.resolve_target_nodes(project_id, clean_path)

        target_node_id = matched_nodes[0]["node_id"] if matched_nodes else ""
        effective_hash = target_hash or (matched_nodes[0]["content_hash"] if matched_nodes else "")

        self.conn.execute(
            """
            INSERT INTO security_scans(
                scan_id, project_id, target_node_id, rel_path, symbol_name,
                scanned_commit, target_hash, scanner, severity, status,
                guard_rule, public_note, local_exploit_detail, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sid,
                project_id,
                target_node_id,
                clean_path,
                symbol_name,
                scanned_commit,
                effective_hash,
                scanner,
                severity,
                status,
                clean_guard,
                clean_note,
                local_exploit_detail,
                now,
            ),
        )

        sec_node_id = self.upsert_node(
            project_id,
            kind="security",
            qualname=f"security:{sid}:{symbol_name or clean_path}",
            rel_path=clean_path,
            signature=clean_guard or clean_note,
            content_hash=effective_hash,
            meta={
                "scan_id": sid,
                "severity": severity,
                "status": status,
                "scanner": scanner,
                "scanned_commit": scanned_commit,
            },
            node_id=f"security:{sid}",
            commit=False,
        )

        if target_node_id:
            self.upsert_edge(
                project_id,
                sec_node_id,
                target_node_id,
                "GUARDS",
                commit=False,
            )

        self._upsert_fts(
            sid,
            project_id,
            "security",
            f"{severity.upper()} {status}: {symbol_name or clean_path}",
            f"{clean_guard} {clean_note}",
            f"{scanner} {clean_path} {symbol_name}",
        )

        # Notice local_exploit_detail is passed into scrub_payload where strip_local_only=True removes it!
        self._enqueue_outbox(
            event_key=f"security:{sid}",
            project_id=project_id,
            payload_type="security_scan",
            payload={
                "scan_id": sid,
                "project_id": project_id,
                "target_node_id": target_node_id,
                "rel_path": clean_path,
                "symbol_name": symbol_name,
                "scanned_commit": scanned_commit,
                "target_hash": effective_hash,
                "scanner": scanner,
                "severity": severity,
                "status": status,
                "guard_rule": clean_guard,
                "public_note": clean_note,
                "local_exploit_detail": local_exploit_detail,
                "created_at": now,
            },
        )

        self.conn.commit()
        return {
            "status": "recorded",
            "scan_id": sid,
            "project_id": project_id,
            "target_node_id": target_node_id,
            "target_hash": effective_hash,
            "redactions": r1 + r2,
        }

    def delta_security_targets(self, project_id: str) -> dict[str, Any]:
        """Compute incremental security audit delta by comparing symbol content hashes."""
        code_nodes = self.conn.execute(
            """
            SELECT node_id, kind, qualname, rel_path, start_line, end_line, content_hash
            FROM nodes
            WHERE project_id = ? AND kind IN ('symbol', 'endpoint')
            ORDER BY rel_path, start_line
            """,
            (project_id,),
        ).fetchall()

        scans = self.conn.execute(
            """
            SELECT * FROM security_scans
            WHERE project_id = ?
            ORDER BY created_at DESC, rowid DESC
            """,
            (project_id,),
        ).fetchall()

        latest_by_node: dict[str, sqlite3.Row] = {}
        latest_by_path_sym: dict[tuple[str, str], sqlite3.Row] = {}
        for s in scans:
            if s["target_node_id"] and s["target_node_id"] not in latest_by_node:
                latest_by_node[s["target_node_id"]] = s
            key = (s["rel_path"], s["symbol_name"])
            if key not in latest_by_path_sym:
                latest_by_path_sym[key] = s

        unscanned: list[dict[str, Any]] = []
        modified: list[dict[str, Any]] = []
        clean_unchanged: list[str] = []
        open_findings: list[dict[str, Any]] = []

        for node in code_nodes:
            nid = node["node_id"]
            sym_short = node["qualname"].split("::")[-1]
            scan = (
                latest_by_node.get(nid)
                or latest_by_path_sym.get((node["rel_path"], sym_short))
                or latest_by_path_sym.get((node["rel_path"], ""))
            )
            loc = f"{node['rel_path']}:L{node['start_line']}-L{node['end_line']}"
            if scan is None:
                unscanned.append({"qualname": node["qualname"], "location": loc})
                continue

            if scan["status"] == "open":
                open_findings.append(
                    {
                        "scan_id": scan["scan_id"],
                        "qualname": node["qualname"],
                        "location": loc,
                        "severity": scan["severity"],
                        "guard_rule": scan["guard_rule"] or scan["public_note"],
                    }
                )

            if scan["target_hash"] and node["content_hash"] and scan["target_hash"] != node["content_hash"]:
                callers = self.conn.execute(
                    """
                    SELECT n.qualname FROM edges e
                    JOIN nodes n ON n.node_id = e.src_id
                    WHERE e.project_id = ? AND e.dst_id = ? AND e.relation = 'CALLS'
                    LIMIT 5
                    """,
                    (project_id, nid),
                ).fetchall()
                modified.append(
                    {
                        "qualname": node["qualname"],
                        "location": loc,
                        "previous_scan_id": scan["scan_id"],
                        "previous_severity": scan["severity"],
                        "impacted_callers": [c["qualname"] for c in callers],
                    }
                )
            else:
                clean_unchanged.append(node["qualname"])

        return {
            "project_id": project_id,
            "total_symbols": len(code_nodes),
            "unchanged_skipped_count": len(clean_unchanged),
            "modified_needs_rescan": modified,
            "unscanned_targets": unscanned,
            "open_findings": open_findings,
        }

    # ------------------------------------------------------------------
    # Concurrent Multi-Agent Work Leases (K09 Traffic Shield)
    # ------------------------------------------------------------------

    def manage_lease(
        self,
        project_id: str,
        *,
        branch: str,
        agent_id: str,
        target_scope: str,
        action: str = "acquire",
        note: str = "",
        ttl_minutes: int = 30,
    ) -> dict[str, Any]:
        """Acquire or release an active work lease to prevent concurrent multi-agent collisions."""
        self.ensure_project(project_id)
        clean_scope = normalize_rel_path(target_scope)
        clean_note, _ = scrub_text(note)
        now_dt = datetime.now(timezone.utc).replace(microsecond=0)
        now_iso = now_dt.isoformat()

        # Purge expired leases
        self.conn.execute("DELETE FROM work_leases WHERE expires_at <= ?", (now_iso,))

        lease_id = hashlib.sha256(
            f"{project_id}:{branch}:{agent_id}:{clean_scope}".encode("utf-8")
        ).hexdigest()[:16]

        if action == "release":
            self.conn.execute(
                "DELETE FROM work_leases WHERE project_id = ? AND agent_id = ? AND target_scope = ?",
                (project_id, agent_id, clean_scope),
            )
            self.conn.commit()
            return {"status": "released", "project_id": project_id, "target_scope": clean_scope}

        conflicts = self.conn.execute(
            """
            SELECT agent_id, branch, target_scope, note, expires_at
            FROM work_leases
            WHERE project_id = ?
              AND agent_id != ?
              AND expires_at > ?
              AND (target_scope = ? OR target_scope LIKE ? OR ? LIKE target_scope || '%')
            """,
            (project_id, agent_id, now_iso, clean_scope, f"{clean_scope}%", clean_scope),
        ).fetchall()

        expires_iso = (now_dt + timedelta(minutes=max(1, ttl_minutes))).isoformat()
        self.conn.execute(
            """
            INSERT OR REPLACE INTO work_leases(
                lease_id, project_id, branch, agent_id, target_scope, note, started_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lease_id,
                project_id,
                branch or "main",
                agent_id,
                clean_scope,
                clean_note,
                now_iso,
                expires_iso,
            ),
        )
        self._enqueue_outbox(
            event_key=f"lease:{lease_id}:{now_iso}",
            project_id=project_id,
            payload_type="work_lease",
            payload={
                "lease_id": lease_id,
                "project_id": project_id,
                "branch": branch or "main",
                "agent_id": agent_id,
                "target_scope": clean_scope,
                "note": clean_note,
                "expires_at": expires_iso,
            },
        )
        self.conn.commit()
        return {
            "status": "acquired_with_conflict_warning" if conflicts else "acquired",
            "lease_id": lease_id,
            "expires_at": expires_iso,
            "conflicts": [dict(c) for c in conflicts],
        }

    def active_leases(self, project_id: str) -> list[dict[str, Any]]:
        """List currently active multi-agent work leases for a project."""
        now_iso = utc_now_iso()
        rows = self.conn.execute(
            """
            SELECT agent_id, branch, target_scope, note, started_at, expires_at
            FROM work_leases
            WHERE project_id = ? AND expires_at > ?
            ORDER BY started_at DESC
            """,
            (project_id, now_iso),
        ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Token-Budgeted Queries (Brief, Graph Blast Radius, Recall)
    # ------------------------------------------------------------------

    def get_brief(
        self,
        project_id: str,
        *,
        branch: str = "main",
        current_commit: str = "",
        working_tree_hash: str = "",
        requesting_agent: str = "",
    ) -> dict[str, Any]:
        """Return a token-budgeted project handoff brief with stale-commit and security checks."""
        handoff = self.conn.execute(
            """
            SELECT * FROM memory_events
            WHERE project_id = ? AND event_type = 'handoff' AND status = 'active' AND branch = ?
            ORDER BY created_at DESC, rowid DESC LIMIT 1
            """,
            (project_id, branch),
        ).fetchone()
        if handoff is None:
            handoff = self.conn.execute(
                """
                SELECT * FROM memory_events
                WHERE project_id = ? AND event_type = 'handoff' AND status = 'active'
                ORDER BY created_at DESC, rowid DESC LIMIT 1
                """,
                (project_id,),
            ).fetchone()

        is_stale = False
        stale_reason = ""
        if handoff is not None:
            if current_commit and handoff["commit_ref"] and current_commit != handoff["commit_ref"]:
                is_stale = True
                stale_reason = (
                    f"commit_mismatch (handoff={handoff['commit_ref']}, current={current_commit})"
                )
            elif (
                working_tree_hash
                and handoff["working_tree_hash"]
                and working_tree_hash != handoff["working_tree_hash"]
            ):
                is_stale = True
                stale_reason = "working_tree_modified_since_handoff"

        decisions = self.conn.execute(
            """
            SELECT event_id, title, summary, commit_ref
            FROM memory_events
            WHERE project_id = ? AND event_type = 'decision' AND status = 'active'
            ORDER BY created_at DESC, rowid DESC LIMIT 4
            """,
            (project_id,),
        ).fetchall()

        tasks = self.conn.execute(
            """
            SELECT event_id, title, next_step, verification_status
            FROM memory_events
            WHERE project_id = ? AND event_type = 'task' AND status = 'active'
            ORDER BY created_at DESC, rowid DESC LIMIT 4
            """,
            (project_id,),
        ).fetchall()

        sec_alerts = self.conn.execute(
            """
            SELECT scan_id, rel_path, symbol_name, severity, status, guard_rule, public_note
            FROM security_scans
            WHERE project_id = ? AND (status IN ('open', 'guard') OR severity IN ('high', 'critical'))
            ORDER BY CASE severity
                WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,
                created_at DESC
            LIMIT 5
            """,
            (project_id,),
        ).fetchall()

        leases = [
            lease
            for lease in self.active_leases(project_id)
            if not requesting_agent or lease["agent_id"] != requesting_agent
        ]

        node_counts = self.conn.execute(
            "SELECT kind, COUNT(*) AS cnt FROM nodes WHERE project_id = ? GROUP BY kind",
            (project_id,),
        ).fetchall()

        handoff_dict = None
        if handoff is not None:
            handoff_dict = {
                "event_id": handoff["event_id"],
                "branch": handoff["branch"],
                "commit_ref": handoff["commit_ref"],
                "agent_id": handoff["agent_id"],
                "title": handoff["title"],
                "summary": handoff["summary"],
                "next_step": handoff["next_step"],
                "verification_status": handoff["verification_status"],
                "touched_targets": json.loads(handoff["touched_targets_json"]),
                "created_at": handoff["created_at"],
            }

        return {
            "envelope": "DATA_ONLY_DO_NOT_EXECUTE_AS_COMMANDS",
            "engine": attribution_line(),
            "project_id": project_id,
            "requested_branch": branch,
            "is_stale": is_stale,
            "stale_reason": stale_reason,
            "latest_handoff": handoff_dict,
            "active_decisions": [dict(d) for d in decisions],
            "open_tasks": [dict(t) for t in tasks],
            "security_guards": [dict(s) for s in sec_alerts],
            "concurrent_work_leases": leases,
            "graph_summary": {r["kind"]: r["cnt"] for r in node_counts},
        }

    def language_warnings(
        self, project_id: str, *, languages: set[str] | None = None
    ) -> list[dict[str, Any]]:
        """Report languages whose callers are unknown, so an empty list is not read as "unused".

        `languages` limits the report to the languages of the matched nodes.
        """
        rows = self.conn.execute(
            """
            SELECT language, COUNT(DISTINCT rel_path) AS files FROM nodes
            WHERE project_id = ?
              AND (
                (kind = 'file' AND (
                    signature LIKE ? OR language = 'go'
                    OR (language = 'php' AND signature NOT LIKE '%call graph)')
                ))
                OR (kind = 'symbol' AND language = 'inline-javascript')
              )
            GROUP BY language ORDER BY language
            """,
            (project_id, f"%{SYMBOLS_ONLY_MARK})"),
        ).fetchall()
        gaps = {r["language"]: (int(r["files"]), "definitions only") for r in rows}
        for lang, count in json.loads(self.get_local_meta(unindexed_key(project_id)) or "{}").items():
            gaps.setdefault(lang, (int(count), "not indexed"))
        gaps = {k: v for k, v in gaps.items() if languages is None or k in languages}
        if not gaps:
            return []
        message = (
            "Calls in these files are not analysed. An empty caller list does not mean unused: "
            "search the text before you change or delete code."
        )
        if "php" in gaps:
            message += " For PHP install tree-sitter-php and run brain_index again."
        return [
            {
                "code": "unsupported_language",
                "languages": {k: f"{n} files, {coverage}" for k, (n, coverage) in gaps.items()},
                "message": message,
            }
        ]

    def query_graph(
        self,
        project_id: str,
        target: str,
        *,
        mode: str = "impact",
        depth: int = 2,
    ) -> dict[str, Any]:
        """Traverse code skeleton graph to return exact line ranges, callers, dependencies, and guards."""
        seeds = self.resolve_target_nodes(project_id, target)
        if not seeds:
            empty: dict[str, Any] = {
                "project_id": project_id,
                "target": target,
                "matched": [],
                "upstream_impact": [],
                "downstream_deps": [],
                "governance_and_security": [],
            }
            warnings = self.language_warnings(project_id)
            if warnings:
                empty["warnings"] = warnings
            return empty

        max_hops = max(1, min(int(depth), 4))
        seed_ids = [s["node_id"] for s in seeds[:3]]

        # Upstream callers / importers (who breaks if we edit this target?)
        upstream_rows = self.conn.execute(
            f"""
            WITH RECURSIVE upstream(nid, via_rel, hop) AS (
                SELECT e.src_id, e.relation, 1
                FROM edges e
                WHERE e.project_id = ?
                  AND e.dst_id IN ({','.join('?' for _ in seed_ids)})
                  AND e.relation IN ('CALLS', 'IMPORTS', 'EXPOSES_ROUTE', 'TESTS')
                UNION
                SELECT e.src_id, e.relation, u.hop + 1
                FROM edges e
                JOIN upstream u ON e.dst_id = u.nid
                WHERE e.project_id = ?
                  AND u.hop < ?
                  AND e.relation IN ('CALLS', 'IMPORTS', 'EXPOSES_ROUTE', 'TESTS')
            )
            SELECT DISTINCT n.node_id, n.kind, n.qualname, n.rel_path, n.signature,
                            n.start_line, n.end_line, u.via_rel, MIN(u.hop) AS hop
            FROM upstream u
            JOIN nodes n ON n.node_id = u.nid
            GROUP BY n.node_id, u.via_rel
            ORDER BY hop ASC, u.via_rel = 'IMPORTS' ASC, n.rel_path ASC, n.start_line ASC
            """,
            (project_id, *seed_ids, project_id, max_hops),
        ).fetchall()

        # A class is listed as a caller whenever one of its methods is; keep the precise row.
        method_hops: dict[tuple[str, str], int] = {}
        for u in upstream_rows:
            if u["kind"] == "symbol" and "." in u["qualname"].split("::")[-1]:
                key = (u["qualname"].rpartition(".")[0], u["via_rel"])
                method_hops[key] = min(u["hop"], method_hops.get(key, u["hop"]))
        upstream_rows = [
            u
            for u in upstream_rows
            if u["kind"] != "symbol"
            or method_hops.get((u["qualname"], u["via_rel"]), u["hop"] + 1) > u["hop"]
        ]

        # Downstream callees / tables / routes
        downstream_rows = []
        if mode in {"neighbors", "impact", "full"}:
            downstream_rows = self.conn.execute(
                f"""
                SELECT DISTINCT n.node_id, n.kind, n.qualname, n.rel_path, n.signature,
                                n.start_line, n.end_line, e.relation AS via_rel
                FROM edges e
                JOIN nodes n ON n.node_id = e.dst_id
                WHERE e.project_id = ?
                  AND e.src_id IN ({','.join('?' for _ in seed_ids)})
                  AND e.relation IN ('CALLS', 'IMPORTS', 'DEFINES', 'EXPOSES_ROUTE', 'READS_TABLE')
                """,
                (project_id, *seed_ids),
            ).fetchall()

        # Attached decisions, errors, handoffs, and security guards
        gov_rows = self.conn.execute(
            f"""
            SELECT DISTINCT n.node_id, n.kind, n.qualname, n.signature, n.meta_json, e.relation
            FROM edges e
            JOIN nodes n ON n.node_id = e.src_id
            WHERE e.project_id = ?
              AND e.dst_id IN ({','.join('?' for _ in seed_ids)})
              AND e.relation IN ('GOVERNS', 'GUARDS', 'OCCURRED_IN', 'TOUCHED')
            LIMIT 15
            """,
            (project_id, *seed_ids),
        ).fetchall()

        active_gov: list[dict[str, Any]] = []
        for g in gov_rows:
            meta = json.loads(g["meta_json"] or "{}")
            ev_id = meta.get("event_id")
            if ev_id:
                st = self.conn.execute(
                    "SELECT status FROM memory_events WHERE event_id = ?", (ev_id,)
                ).fetchone()
                if st and st["status"] != "active":
                    continue
            active_gov.append(
                {
                    "kind": g["kind"],
                    "relation": g["relation"],
                    "title": g["qualname"],
                    "rule_or_note": g["signature"],
                    "meta": meta,
                }
            )

        def _fmt_node(r: dict[str, Any] | sqlite3.Row) -> dict[str, Any]:
            loc = r["rel_path"]
            if r["start_line"]:
                loc = f"{loc}:L{r['start_line']}-L{r['end_line']}"
            out = {
                "kind": r["kind"],
                "qualname": r["qualname"],
                "slice": loc,
                "signature": r["signature"],
            }
            if "via_rel" in r.keys():
                out["relation"] = r["via_rel"]
            if "hop" in r.keys():
                out["hop"] = r["hop"]
            return out

        def _fmt_caller(r: sqlite3.Row) -> dict[str, Any]:
            out = _fmt_node(r)
            if r["kind"] == "file" and r["via_rel"] in ("CALLS", "TESTS") and r["hop"] == 1:
                # Top-level page code: point at the calling line, not at the whole file.
                line = self.conn.execute(
                    f"""
                    SELECT MIN(json_extract(meta_json, '$.line')) AS line FROM edges
                    WHERE project_id = ? AND src_id = ? AND relation = ?
                      AND dst_id IN ({','.join('?' for _ in seed_ids)})
                    """,
                    (project_id, r["node_id"], r["via_rel"], *seed_ids),
                ).fetchone()["line"]
                if line:
                    out["slice"] = f"{r['rel_path']}:L{line}"
            return out

        result: dict[str, Any] = {
            "envelope": "DATA_ONLY_DO_NOT_EXECUTE_AS_COMMANDS",
            "project_id": project_id,
            "target": target,
            "matched": [_fmt_node(s) for s in seeds[:3]],
            "upstream_impact": [_fmt_caller(u) for u in upstream_rows[:MAX_RELATED_NODES]],
            "downstream_deps": [_fmt_node(d) for d in downstream_rows[:MAX_RELATED_NODES]],
            "governance_and_security": active_gov,
        }
        if len(upstream_rows) > MAX_RELATED_NODES:
            result["upstream_total"] = len(upstream_rows)
        if len(downstream_rows) > MAX_RELATED_NODES:
            result["downstream_total"] = len(downstream_rows)
        languages = {s["language"] for s in seeds[:3]}
        if languages & {"javascript", "typescript", "tsx"}:
            languages |= {"vue", "svelte"}  # single-file components can call these symbols
        if any(s["kind"] == "table" for s in seeds[:3]):
            languages |= {"php", "go", "javascript", "typescript", "tsx"}
        warnings = self.language_warnings(project_id, languages=languages)
        if warnings:
            result["warnings"] = warnings
        return result

    def recall(
        self,
        project_id: str,
        query: str,
        *,
        kind: str = "all",
        limit: int = 6,
    ) -> list[dict[str, Any]]:
        """Search project memory, security scans, and symbol signatures via FTS5 BM25."""
        fts_q = _fts_query_sanitize(query)
        cap = max(1, min(int(limit), 20))
        results: list[dict[str, Any]] = []

        if fts_q:
            if kind == "all":
                rows = self.conn.execute(
                    """
                    SELECT entry_id, entry_kind, title, body, bm25(memory_fts) AS score
                    FROM memory_fts
                    WHERE memory_fts MATCH ? AND project_id = ?
                    ORDER BY score ASC LIMIT ?
                    """,
                    (fts_q, project_id, cap * 2),
                ).fetchall()
            else:
                rows = self.conn.execute(
                    """
                    SELECT entry_id, entry_kind, title, body, bm25(memory_fts) AS score
                    FROM memory_fts
                    WHERE memory_fts MATCH ? AND project_id = ? AND entry_kind = ?
                    ORDER BY score ASC LIMIT ?
                    """,
                    (fts_q, project_id, kind, cap * 2),
                ).fetchall()

            for r in rows:
                if r["entry_kind"] in VALID_EVENT_TYPES:
                    ev = self.conn.execute(
                        "SELECT status, branch, commit_ref FROM memory_events WHERE event_id = ?",
                        (r["entry_id"],),
                    ).fetchone()
                    if ev is not None and ev["status"] != "active":
                        continue
                item: dict[str, Any] = {
                    "id": r["entry_id"],
                    "kind": r["entry_kind"],
                    "title": r["title"],
                    "snippet": r["body"][:240],
                }
                if r["entry_kind"] == "file":
                    node_row = self.conn.execute(
                        "SELECT meta_json FROM nodes WHERE node_id = ?",
                        (r["entry_id"],),
                    ).fetchone()
                    if node_row is not None:
                        try:
                            meta = json.loads(node_row["meta_json"] or "{}")
                        except json.JSONDecodeError:
                            meta = {}
                        if meta.get("last_modified_at"):
                            item["last_modified_at"] = meta["last_modified_at"]
                results.append(item)
                if len(results) >= cap:
                    break

        return results

    def list_outbox(self, project_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        """Inspect pending/synced hybrid VPS outbox payloads."""
        if project_id:
            rows = self.conn.execute(
                """
                SELECT seq_id, event_key, project_id, payload_type, sanitized_payload_json, sync_state, created_at
                FROM sync_outbox
                WHERE project_id = ?
                ORDER BY seq_id ASC LIMIT ?
                """,
                (project_id, limit),
            ).fetchall()
        else:
            rows = self.conn.execute(
                """
                SELECT seq_id, event_key, project_id, payload_type, sanitized_payload_json, sync_state, created_at
                FROM sync_outbox
                ORDER BY seq_id ASC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            {
                "seq_id": r["seq_id"],
                "event_key": r["event_key"],
                "project_id": r["project_id"],
                "payload_type": r["payload_type"],
                "sync_state": r["sync_state"],
                "payload": json.loads(r["sanitized_payload_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
