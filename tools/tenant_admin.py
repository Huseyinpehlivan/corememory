#!/usr/bin/env python3
"""Managed VPS Tenant Space Provisioner for CoreMemory Hub.

Allocates physically isolated SQLite databases (`data/tenants/<tenant_id>.db`)
with per-tenant project/node quotas and SHA-256 hashed Bearer tokens (plaintext
tokens are displayed ONCE at creation/rotation and never stored on disk).

Changes to `data/tenants/registry.json` are picked up automatically by the
running Hub server (`mtime` hot-reload) with zero service downtime.

Usage:
    python3 tools/tenant_admin.py create musteri-ajans --name "Örnek Ajans" --contact "dev@ornek.com" --max-projects 10
    python3 tools/tenant_admin.py list
    python3 tools/tenant_admin.py suspend musteri-ajans
    python3 tools/tenant_admin.py resume  musteri-ajans
    python3 tools/tenant_admin.py rotate  musteri-ajans

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from corememory.hub_server import is_valid_tenant_slug  # noqa: E402
from corememory.store import BrainStore  # noqa: E402


def _chmod_private(path: Path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _load_registry(reg_path: Path) -> dict[str, Any]:
    if not reg_path.is_file():
        return {"version": 1, "tenants": {}}
    data = json.loads(reg_path.read_text(encoding="utf-8"))
    if "tenants" not in data or not isinstance(data["tenants"], dict):
        data["tenants"] = {}
    return data


def _save_registry(reg_path: Path, data: dict[str, Any]) -> None:
    reg_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = reg_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _chmod_private(tmp)
    tmp.replace(reg_path)
    _chmod_private(reg_path)


def _issue_token_pair(tenant_id: str) -> tuple[str, str, list[dict[str, Any]]]:
    writer_raw = f"cmw_{tenant_id}_{secrets.token_hex(24)}"
    reader_raw = f"cmr_{tenant_id}_{secrets.token_hex(24)}"
    hashed_list = [
        {
            "agent_id": f"{tenant_id}-writer",
            "can_write": True,
            "token_sha256": hashlib.sha256(writer_raw.encode("utf-8")).hexdigest(),
        },
        {
            "agent_id": f"{tenant_id}-observer",
            "can_write": False,
            "token_sha256": hashlib.sha256(reader_raw.encode("utf-8")).hexdigest(),
        },
    ]
    return writer_raw, reader_raw, hashed_list


def cmd_create(args: argparse.Namespace) -> dict[str, Any]:
    tid = args.tenant_id.strip().lower()
    if not is_valid_tenant_slug(tid):
        raise SystemExit(
            f"Geçersiz alan adı (tenant_id): '{tid}'. 2-40 karakter, küçük harf/rakam/tire kullanın ('default' yasak)."
        )

    tenants_dir = Path(args.data_dir) / "tenants"
    reg_path = tenants_dir / "registry.json"
    reg = _load_registry(reg_path)
    if tid in reg["tenants"]:
        raise SystemExit(f"Alan zaten mevcut: '{tid}'. Anahtar yenilemek için 'rotate' komutunu kullanın.")

    tenants_dir.mkdir(parents=True, exist_ok=True)
    db_file = tenants_dir / f"{tid}.db"
    delivery = getattr(args, "delivery", None)
    if os.path.lexists(db_file):
        raise SystemExit("Database already exists. Inspect it before provisioning.")
    writer_tok, reader_tok, hashed_tokens = _issue_token_pair(tid)
    if delivery:
        from handoff import seal
        directory, writer_key, writer_fp, reader_key, reader_fp = delivery
        try:
            seal(Path(directory), tid, writer_tok, reader_tok,
                 [(writer_key, writer_fp), (reader_key, reader_fp)])
        except (ValueError, OSError, TypeError):
            raise SystemExit("Delivery failed before activation. Check keys and output directory.") from None
    with BrainStore(db_file):
        pass
    _chmod_private(db_file)

    now = datetime.now(timezone.utc).isoformat()
    reg["tenants"][tid] = {
        "display_name": args.name or tid,
        "contact": args.contact or "",
        "plan": args.plan,
        "status": "active",
        "max_projects": args.max_projects,
        "max_nodes": args.max_nodes,
        "created_at": now,
        "updated_at": now,
        "tokens": hashed_tokens,
    }
    _save_registry(reg_path, reg)

    if delivery:
        return {"status": "tenant_created", "tenant_id": tid, "delivery": "encrypted_files_ready"}
    hub_url = (args.hub_url or os.environ.get("COREMEMORY_HUB_URL", "https://memory.pehlivancore.com")).rstrip("/")
    return {
        "status": "tenant_created",
        "tenant_id": tid,
        "display_name": args.name or tid,
        "isolated_db": str(db_file),
        "hub_url": hub_url,
        "openapi_url": f"{hub_url}/openapi.json",
        "quotas": {"max_projects": args.max_projects, "max_nodes": args.max_nodes},
        "credentials_shown_once": {
            "writer_token": writer_tok,
            "reader_token": reader_tok,
        },
        "customer_quickstart": f"python tools/connect_agents.py --url {hub_url} --auto-wire",
    }


def cmd_list(args: argparse.Namespace) -> dict[str, Any]:
    tenants_dir = Path(args.data_dir) / "tenants"
    reg = _load_registry(tenants_dir / "registry.json")
    rows: list[dict[str, Any]] = []
    for tid, meta in sorted(reg["tenants"].items()):
        db_file = tenants_dir / f"{tid}.db"
        p_cnt, n_cnt, bytes_sz = 0, 0, 0
        if db_file.is_file():
            bytes_sz = db_file.stat().st_size
            conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
            try:
                p_cnt = int(conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0])
                n_cnt = int(conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0])
            except sqlite3.Error:
                pass
            finally:
                conn.close()
        rows.append(
            {
                "tenant_id": tid,
                "display_name": meta.get("display_name", tid),
                "contact": meta.get("contact", ""),
                "plan": meta.get("plan", "managed"),
                "status": meta.get("status", "active"),
                "projects": f"{p_cnt}/{meta.get('max_projects', 0) or 'unlimited'}",
                "nodes": f"{n_cnt}/{meta.get('max_nodes', 0) or 'unlimited'}",
                "db_bytes": bytes_sz,
                "created_at": meta.get("created_at", ""),
            }
        )
    return {"tenant_count": len(rows), "tenants": rows}


def cmd_set_status(args: argparse.Namespace, new_status: str) -> dict[str, Any]:
    tid = args.tenant_id.strip().lower()
    reg_path = Path(args.data_dir) / "tenants" / "registry.json"
    reg = _load_registry(reg_path)
    if tid not in reg["tenants"]:
        raise SystemExit(f"Alan bulunamadı: '{tid}'")
    reg["tenants"][tid]["status"] = new_status
    reg["tenants"][tid]["updated_at"] = datetime.now(timezone.utc).isoformat()
    _save_registry(reg_path, reg)
    return {"status": "updated", "tenant_id": tid, "new_status": new_status}


def cmd_rotate(args: argparse.Namespace) -> dict[str, Any]:
    tid = args.tenant_id.strip().lower()
    reg_path = Path(args.data_dir) / "tenants" / "registry.json"
    reg = _load_registry(reg_path)
    if tid not in reg["tenants"]:
        raise SystemExit(f"Alan bulunamadı: '{tid}'")
    writer_tok, reader_tok, hashed_tokens = _issue_token_pair(tid)
    reg["tenants"][tid]["tokens"] = hashed_tokens
    reg["tenants"][tid]["updated_at"] = datetime.now(timezone.utc).isoformat()
    _save_registry(reg_path, reg)
    return {
        "status": "tokens_rotated",
        "tenant_id": tid,
        "credentials_shown_once": {
            "writer_token": writer_tok,
            "reader_token": reader_tok,
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="CoreMemory Managed VPS Tenant Space Admin")
    ap.add_argument("--data-dir", default="data", help="Hub data directory containing tenants/")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_c = sub.add_parser("create", help="Allocate a new physically isolated VPS tenant space")
    p_c.add_argument("tenant_id", help="Lowercase slug (e.g. acme-dev)")
    p_c.add_argument("--delivery", nargs=5, metavar=("NEW_DIR", "WRITER_PEM", "WRITER_SHA256",
                                                     "READER_PEM", "READER_SHA256"),
                     help="Encrypt both roles to verified public keys instead of printing tokens")
    p_c.add_argument("--name", default="", help="Customer or team display name")
    p_c.add_argument("--contact", default="", help="Customer email or handle")
    p_c.add_argument("--plan", default="managed-vps", help="Plan label")
    p_c.add_argument("--max-projects", type=int, default=5, help="Max projects quota (0 = unlimited)")
    p_c.add_argument("--max-nodes", type=int, default=25000, help="Max graph nodes quota (0 = unlimited)")
    p_c.add_argument("--hub-url", default="", help="Public Hub URL for onboarding output")

    sub.add_parser("list", help="List all tenant spaces and live quota usage")

    p_s = sub.add_parser("suspend", help="Immediately suspend a tenant space (403 on next request)")
    p_s.add_argument("tenant_id")

    p_r = sub.add_parser("resume", help="Re-activate a suspended tenant space")
    p_r.add_argument("tenant_id")

    p_rot = sub.add_parser("rotate", help="Rotate writer & reader tokens for a tenant space")
    p_rot.add_argument("tenant_id")

    args = ap.parse_args(argv)
    if args.cmd == "create":
        out = cmd_create(args)
    elif args.cmd == "list":
        out = cmd_list(args)
    elif args.cmd == "suspend":
        out = cmd_set_status(args, "suspended")
    elif args.cmd == "resume":
        out = cmd_set_status(args, "active")
    else:
        out = cmd_rotate(args)

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
