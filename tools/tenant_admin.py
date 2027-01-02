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
from datetime import datetime, timedelta, timezone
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


def _parse_iso_utc(raw: str) -> datetime | None:
    text = (raw or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _resolve_expires_at(days: int | None, expires_at: str, base: datetime | None = None) -> str:
    if expires_at:
        parsed = _parse_iso_utc(expires_at)
        if parsed is None:
            raise SystemExit("Geçersiz --expires-at tarihi. ISO-8601 formatı kullanın (ör. 2027-02-01T00:00:00Z).")
        return parsed.isoformat()
    if days is not None:
        if days <= 0:
            raise SystemExit("--days pozitif bir tam sayı olmalıdır.")
        anchor = base or datetime.now(timezone.utc)
        return (anchor + timedelta(days=days)).isoformat()
    return ""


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

    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat()
    expires_at = _resolve_expires_at(getattr(args, "days", None), getattr(args, "expires_at", ""), base=now_dt)
    billing_status = getattr(args, "billing_status", "") or ("pilot" if expires_at else "active")
    reg["tenants"][tid] = {
        "display_name": args.name or tid,
        "contact": args.contact or "",
        "plan": args.plan,
        "billing_status": billing_status,
        "status": "active",
        "max_projects": args.max_projects,
        "max_nodes": args.max_nodes,
        "expires_at": expires_at,
        "notes": getattr(args, "notes", "") or "",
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
                "billing_status": meta.get("billing_status", ""),
                "status": meta.get("status", "active"),
                "suspended_reason": meta.get("suspended_reason", ""),
                "expires_at": meta.get("expires_at", ""),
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
    if new_status == "active":
        reg["tenants"][tid].pop("suspended_reason", None)
    elif getattr(args, "reason", ""):
        reg["tenants"][tid]["suspended_reason"] = args.reason
    reg["tenants"][tid]["updated_at"] = datetime.now(timezone.utc).isoformat()
    _save_registry(reg_path, reg)
    return {"status": "updated", "tenant_id": tid, "new_status": new_status}


def cmd_renew(args: argparse.Namespace) -> dict[str, Any]:
    tid = args.tenant_id.strip().lower()
    reg_path = Path(args.data_dir) / "tenants" / "registry.json"
    reg = _load_registry(reg_path)
    if tid not in reg["tenants"]:
        raise SystemExit(f"Alan bulunamadı: '{tid}'")
    meta = reg["tenants"][tid]
    now_dt = datetime.now(timezone.utc)
    anchor = now_dt
    if not getattr(args, "from_now", False):
        cur_exp = _parse_iso_utc(str(meta.get("expires_at", "")))
        if cur_exp is not None and cur_exp > now_dt:
            anchor = cur_exp
    new_exp = _resolve_expires_at(getattr(args, "days", None), getattr(args, "expires_at", ""), base=anchor)
    if not new_exp:
        raise SystemExit("--days veya --expires-at belirtin.")
    meta["expires_at"] = new_exp
    if getattr(args, "billing_status", ""):
        meta["billing_status"] = args.billing_status
    if getattr(args, "plan", ""):
        meta["plan"] = args.plan
    if not getattr(args, "no_resume", False) and meta.get("status") == "suspended":
        meta["status"] = "active"
        meta.pop("suspended_reason", None)
    meta["updated_at"] = now_dt.isoformat()
    _save_registry(reg_path, reg)
    return {
        "status": "renewed",
        "tenant_id": tid,
        "account_status": meta.get("status", "active"),
        "billing_status": meta.get("billing_status", ""),
        "plan": meta.get("plan", ""),
        "expires_at": new_exp,
    }


def cmd_check_expiry(args: argparse.Namespace) -> dict[str, Any]:
    reg_path = Path(args.data_dir) / "tenants" / "registry.json"
    reg = _load_registry(reg_path)
    now_dt = datetime.now(timezone.utc)
    warn_cutoff = now_dt + timedelta(hours=max(0, int(args.warn_hours)))
    apply_changes = bool(getattr(args, "apply", False))

    suspended_now: list[dict[str, Any]] = []
    expiring_soon: list[dict[str, Any]] = []
    active_count = 0
    suspended_count = 0
    dirty = False

    for tid, meta in sorted(reg["tenants"].items()):
        cur_status = str(meta.get("status", "active"))
        exp_raw = str(meta.get("expires_at", "")).strip()
        exp_dt = _parse_iso_utc(exp_raw) if exp_raw else None

        if cur_status == "active" and exp_dt is not None and exp_dt <= now_dt:
            entry = {
                "tenant_id": tid,
                "contact": meta.get("contact", ""),
                "plan": meta.get("plan", ""),
                "billing_status": meta.get("billing_status", ""),
                "expires_at": exp_dt.isoformat(),
            }
            if apply_changes:
                meta["status"] = "suspended"
                meta["suspended_reason"] = "expired"
                meta["updated_at"] = now_dt.isoformat()
                dirty = True
                suspended_count += 1
            else:
                active_count += 1
            suspended_now.append(entry)
            continue

        if cur_status == "active":
            active_count += 1
            if exp_dt is not None and exp_dt <= warn_cutoff:
                hours_left = round((exp_dt - now_dt).total_seconds() / 3600.0, 1)
                expiring_soon.append(
                    {
                        "tenant_id": tid,
                        "contact": meta.get("contact", ""),
                        "plan": meta.get("plan", ""),
                        "billing_status": meta.get("billing_status", ""),
                        "expires_at": exp_dt.isoformat(),
                        "hours_left": hours_left,
                    }
                )
        elif cur_status == "suspended":
            suspended_count += 1

    if dirty:
        _save_registry(reg_path, reg)

    return {
        "checked_at": now_dt.isoformat(),
        "mode": "apply" if apply_changes else "dry_run",
        "expired_count": len(suspended_now),
        "suspended_now": suspended_now,
        "expiring_soon": expiring_soon,
        "active_count": active_count,
        "suspended_count": suspended_count,
    }


def cmd_pilot_metrics(args: argparse.Namespace) -> dict[str, Any]:
    tenants_dir = Path(args.data_dir) / "tenants"
    reg = _load_registry(tenants_dir / "registry.json")
    rows: list[dict[str, Any]] = []
    for tid, meta in sorted(reg["tenants"].items()):
        db_file = tenants_dir / f"{tid}.db"
        p_cnt, n_cnt, e_cnt, handoff_cnt = 0, 0, 0, 0
        first_handoff_at, last_event_at = "", ""
        ttff_seconds: float | None = None

        if db_file.is_file():
            conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
            try:
                p_cnt = int(conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0])
                n_cnt = int(conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0])
                e_cnt = int(conn.execute("SELECT COUNT(*) FROM memory_events").fetchone()[0])
                h_row = conn.execute(
                    "SELECT COUNT(*), MIN(created_at) FROM memory_events WHERE LOWER(event_type) = 'handoff'"
                ).fetchone()
                handoff_cnt = int(h_row[0] or 0)
                first_handoff_at = str(h_row[1] or "")
                last_row = conn.execute("SELECT MAX(created_at) FROM memory_events").fetchone()
                last_event_at = str(last_row[0] or "")
            except sqlite3.Error:
                pass
            finally:
                conn.close()

        created_dt = _parse_iso_utc(str(meta.get("created_at", "")))
        first_h_dt = _parse_iso_utc(first_handoff_at) if first_handoff_at else None
        if created_dt is not None and first_h_dt is not None:
            ttff_seconds = max(0.0, round((first_h_dt - created_dt).total_seconds(), 1))

        rows.append(
            {
                "tenant_id": tid,
                "plan": meta.get("plan", ""),
                "billing_status": meta.get("billing_status", ""),
                "status": meta.get("status", "active"),
                "expires_at": meta.get("expires_at", ""),
                "projects": p_cnt,
                "nodes": n_cnt,
                "total_events": e_cnt,
                "handoff_count": handoff_cnt,
                "first_handoff_at": first_handoff_at,
                "time_to_first_handoff_seconds": ttff_seconds,
                "last_event_at": last_event_at,
            }
        )
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "tenant_count": len(rows),
        "tenants": rows,
    }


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
    p_c.add_argument("--billing-status", default="", help="Billing/pilot status (e.g. pilot, trial, paid)")
    p_c.add_argument("--days", type=int, default=None, help="Validity duration in days from creation")
    p_c.add_argument("--expires-at", default="", help="Explicit UTC ISO-8601 expiry timestamp")
    p_c.add_argument("--notes", default="", help="Non-secret operational note (e.g. verified channel)")
    p_c.add_argument("--max-projects", type=int, default=5, help="Max projects quota (0 = unlimited)")
    p_c.add_argument("--max-nodes", type=int, default=25000, help="Max graph nodes quota (0 = unlimited)")
    p_c.add_argument("--hub-url", default="", help="Public Hub URL for onboarding output")

    sub.add_parser("list", help="List all tenant spaces and live quota usage")

    p_s = sub.add_parser("suspend", help="Immediately suspend a tenant space (403 on next request)")
    p_s.add_argument("tenant_id")
    p_s.add_argument("--reason", default="manual", help="Non-secret suspension reason")

    p_r = sub.add_parser("resume", help="Re-activate a suspended tenant space")
    p_r.add_argument("tenant_id")

    p_ren = sub.add_parser("renew", help="Extend tenant expiry and optionally reactivate after payment")
    p_ren.add_argument("tenant_id")
    p_ren.add_argument("--days", type=int, default=None, help="Extend validity by N days")
    p_ren.add_argument("--expires-at", default="", help="Explicit UTC ISO-8601 expiry timestamp")
    p_ren.add_argument("--billing-status", default="", help="Update billing status (e.g. paid, pilot)")
    p_ren.add_argument("--plan", default="", help="Optionally update plan label")
    p_ren.add_argument("--from-now", action="store_true", help="Count --days from now instead of current expiry")
    p_ren.add_argument("--no-resume", action="store_true", help="Do not automatically reactivate a suspended tenant")

    p_ce = sub.add_parser("check-expiry", help="Check and optionally auto-suspend expired tenant spaces")
    p_ce.add_argument("--apply", action="store_true", help="Suspend expired active tenants in registry.json")
    p_ce.add_argument("--warn-hours", type=int, default=72, help="Report active tenants expiring within N hours")

    sub.add_parser("pilot-metrics", help="Report per-tenant handoff latency and repeat usage metrics")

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
    elif args.cmd == "renew":
        out = cmd_renew(args)
    elif args.cmd == "check-expiry":
        out = cmd_check_expiry(args)
    elif args.cmd == "pilot-metrics":
        out = cmd_pilot_metrics(args)
    else:
        out = cmd_rotate(args)

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
