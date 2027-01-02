"""Local-to-VPS Hybrid Sync Client for CoreMemory.

Pushes sanitized `sync_outbox` records and zero-code-body structural skeleton
graphs from Monster PC to the Hermes VPS Hub (`memory.pehlivancore.com`), and
provides remote read helpers when working from secondary devices.

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import urllib.parse
import urllib.request
from typing import Any

from .scrubber import scrub_payload
from .store import BrainStore


def load_local_dotenv(dotenv_path: Path | None = None) -> dict[str, str]:
    """Read key=value pairs from workspace `.env` without overwriting active env vars."""
    candidate = dotenv_path or (Path(__file__).resolve().parents[2] / ".env")
    loaded: dict[str, str] = {}
    if not candidate.is_file():
        return loaded
    for raw_line in candidate.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        key = k.strip()
        val = v.strip().strip("'\"")
        if key:
            loaded[key] = val
    return loaded


class HybridSyncClient:
    """Authenticated HTTPS/HTTP client connecting local BrainStore to VPS Hub."""

    def __init__(
        self,
        hub_url: str | None = None,
        token: str | None = None,
        *,
        timeout_sec: float = 15.0,
    ) -> None:
        dotenv_vals = load_local_dotenv()
        raw_url = (
            hub_url
            or os.environ.get("COREMEMORY_HUB_URL", "")
            or dotenv_vals.get("COREMEMORY_HUB_URL", "")
        ).strip().rstrip("/")
        raw_tok = (
            token
            or os.environ.get("COREMEMORY_HUB_TOKEN", "")
            or dotenv_vals.get("COREMEMORY_HUB_TOKEN", "")
        ).strip()
        if not raw_url:
            raise ValueError("Hub URL is required (pass hub_url or set COREMEMORY_HUB_URL in .env)")
        if not raw_tok or raw_tok.startswith("PASTE_") or raw_tok.startswith("REPLACE_"):
            raise ValueError("Valid Hub token is required (set COREMEMORY_HUB_TOKEN in local .env)")
        self.hub_url = raw_url
        self.token = raw_tok
        self.timeout_sec = timeout_sec

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self.hub_url}{path}"
        data = None
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
            "User-Agent": "CoreMemory-SyncClient/0.2.0 (+https://pehlivancore.com)",
        }
        if body is not None:
            clean_body, _ = scrub_payload(body, strip_local_only=True)
            data = json.dumps(clean_body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}

    def export_project_skeleton(self, store: BrainStore, project_id: str) -> dict[str, Any]:
        """Build a zero-source-code structural skeleton snapshot for VPS sync."""
        proj = store.conn.execute(
            "SELECT last_indexed_commit FROM projects WHERE project_id = ?", (project_id,)
        ).fetchone()
        commit_ref = proj["last_indexed_commit"] if proj else ""

        structural_kinds = ("file", "symbol", "endpoint", "table", "doc")
        nodes = store.conn.execute(
            f"""
            SELECT node_id, kind, qualname, rel_path, signature, start_line, end_line, content_hash, language
            FROM nodes
            WHERE project_id = ? AND kind IN ({','.join('?' for _ in structural_kinds)})
            """,
            (project_id, *structural_kinds),
        ).fetchall()
        node_ids = {n["node_id"] for n in nodes}

        edges = store.conn.execute(
            """
            SELECT src_id, dst_id, relation
            FROM edges
            WHERE project_id = ?
              AND relation IN ('DEFINES', 'CALLS', 'IMPORTS', 'EXPOSES_ROUTE', 'READS_TABLE', 'TESTS')
            """,
            (project_id,),
        ).fetchall()

        return {
            "payload_type": "graph_skeleton_snapshot",
            "project_id": project_id,
            "payload": {
                "commit_ref": commit_ref,
                "nodes": [dict(n) for n in nodes],
                "edges": [
                    dict(e)
                    for e in edges
                    if e["src_id"] in node_ids and e["dst_id"] in node_ids
                ],
            },
        }

    def push_pending(
        self,
        store: BrainStore,
        *,
        project_id: str | None = None,
        include_skeleton: bool = True,
        batch_limit: int = 100,
    ) -> dict[str, Any]:
        """Push pending sanitized `sync_outbox` records (and optional skeleton graph) to VPS Hub."""
        if project_id:
            rows = store.conn.execute(
                """
                SELECT seq_id, project_id, payload_type, sanitized_payload_json
                FROM sync_outbox
                WHERE sync_state = 'pending' AND project_id = ?
                ORDER BY seq_id ASC LIMIT ?
                """,
                (project_id, batch_limit),
            ).fetchall()
        else:
            rows = store.conn.execute(
                """
                SELECT seq_id, project_id, payload_type, sanitized_payload_json
                FROM sync_outbox
                WHERE sync_state = 'pending'
                ORDER BY seq_id ASC LIMIT ?
                """,
                (batch_limit,),
            ).fetchall()

        items: list[dict[str, Any]] = []
        seq_ids: list[int] = []
        projects_seen: set[str] = set()

        for r in rows:
            seq_ids.append(int(r["seq_id"]))
            projects_seen.add(r["project_id"])
            items.append(
                {
                    "project_id": r["project_id"],
                    "payload_type": r["payload_type"],
                    "payload": json.loads(r["sanitized_payload_json"]),
                }
            )

        if project_id:
            projects_seen.add(project_id)
        elif include_skeleton:
            for prow in store.conn.execute("SELECT project_id FROM projects").fetchall():
                projects_seen.add(prow["project_id"])

        if include_skeleton:
            for pid in sorted(projects_seen):
                snap = self.export_project_skeleton(store, pid)
                if snap["payload"]["nodes"]:
                    items.append(snap)

        if not items:
            return {"status": "nothing_to_sync", "pushed_outbox_rows": 0}

        hub_resp = self._request("POST", "/api/v1/sync/push", {"items": items})

        if seq_ids:
            placeholders = ",".join("?" for _ in seq_ids)
            store.conn.execute(
                f"UPDATE sync_outbox SET sync_state = 'synced' WHERE seq_id IN ({placeholders})",
                seq_ids,
            )
            store.conn.commit()

        return {
            "status": "synced",
            "pushed_outbox_rows": len(seq_ids),
            "hub_response": hub_resp,
        }

    def fetch_remote_brief(
        self,
        project_id: str,
        *,
        branch: str = "main",
        current_commit: str = "",
    ) -> dict[str, Any]:
        qs = urllib.parse.urlencode({"branch": branch, "commit": current_commit})
        pid_enc = urllib.parse.quote(project_id, safe="")
        return self._request("GET", f"/api/v1/brief/{pid_enc}?{qs}")

    def fetch_remote_graph(
        self,
        project_id: str,
        target: str,
        *,
        mode: str = "impact",
        depth: int = 2,
    ) -> dict[str, Any]:
        qs = urllib.parse.urlencode({"target": target, "mode": mode, "depth": str(depth)})
        pid_enc = urllib.parse.quote(project_id, safe="")
        return self._request("GET", f"/api/v1/graph/{pid_enc}?{qs}")
