#!/usr/bin/env python3
"""Online SQLite backup and isolated disaster-recovery restore verifier for CoreMemory.

Performs hot online backups via `sqlite3.Connection.backup()` (safe with WAL mode)
and verifies isolated restoration in a separate temporary environment by running
SQLite integrity checks, booting an isolated Hub server on an ephemeral localhost
port, validating HTTP endpoints and static `/brain/` HTML generation, and tearing
down without touching active production services.

Usage:
    python3 tools/backup_restore.py backup --db data/corememory.db --backup-dir data/backups
    python3 tools/backup_restore.py verify --backup data/backups/corememory-latest.db
    python3 tools/backup_restore.py drill  --db data/corememory.db --backup-dir data/backups

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from corememory.hub_server import create_hub_server  # noqa: E402


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _collect_db_counts(conn: sqlite3.Connection) -> dict[str, int]:
    tables = ("projects", "nodes", "edges", "memory_events", "security_scans", "work_leases")
    existing = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    counts: dict[str, int] = {}
    for tbl in tables:
        if tbl in existing:
            counts[tbl] = int(conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
    return counts


def create_online_backup(
    db_path: Path,
    backup_dir: Path,
    label: str = "",
    retain: int = 14,
) -> dict[str, Any]:
    """Create an atomic hot SQLite backup using `sqlite3.Connection.backup`."""
    if not db_path.is_file():
        raise FileNotFoundError(f"Database file not found: {db_path}")

    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    suffix = f"-{label}" if label else ""
    dest = backup_dir / f"corememory.db.bak-{stamp}{suffix}"

    src_conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    dst_conn = sqlite3.connect(str(dest))
    try:
        src_conn.backup(dst_conn)
        dst_conn.commit()
        counts = _collect_db_counts(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    try:
        os.chmod(dest, 0o600)
    except OSError:
        pass

    digest = _sha256_file(dest)
    pruned = 0
    if retain > 0:
        existing_baks = sorted(
            (p for p in backup_dir.glob("corememory.db.bak-*") if p.is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for old_bak in existing_baks[retain:]:
            try:
                old_bak.unlink()
                pruned += 1
            except OSError:
                pass

    return {
        "status": "backup_created",
        "source_db": str(db_path),
        "backup_file": str(dest),
        "bytes": dest.stat().st_size,
        "sha256": digest,
        "counts": counts,
        "pruned_old_backups": pruned,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def verify_isolated_restore(backup_file: Path) -> dict[str, Any]:
    """Restore `backup_file` into an isolated temp directory and verify Hub + Brain Web."""
    if not backup_file.is_file():
        raise FileNotFoundError(f"Backup file not found: {backup_file}")

    with tempfile.TemporaryDirectory(prefix="corememory-restore-drill-") as tmp:
        tmp_dir = Path(tmp)
        restored_db = tmp_dir / "restored_corememory.db"

        # Restore into isolated SQLite file via SQLite backup API
        src_conn = sqlite3.connect(f"file:{backup_file}?mode=ro", uri=True)
        dst_conn = sqlite3.connect(str(restored_db))
        try:
            src_conn.backup(dst_conn)
            dst_conn.commit()
            integrity = dst_conn.execute("PRAGMA integrity_check").fetchone()[0]
            fk_issues = dst_conn.execute("PRAGMA foreign_key_check").fetchall()
            counts = _collect_db_counts(dst_conn)
            project_ids = [
                r[0]
                for r in dst_conn.execute(
                    "SELECT project_id FROM projects ORDER BY project_id"
                ).fetchall()
            ]
        finally:
            dst_conn.close()
            src_conn.close()

        if integrity != "ok":
            raise RuntimeError(f"SQLite integrity_check failed: {integrity}")
        if fk_issues:
            raise RuntimeError(f"SQLite foreign_key_check found {len(fk_issues)} issue(s)")

        # Boot isolated Hub server on ephemeral port (never touches 3015/3010/3011)
        drill_token = "drill_readonly_ephemeral_token"
        hub = create_hub_server(
            host="127.0.0.1",
            port=0,
            db_path=restored_db,
            writer_tokens="",
            reader_tokens=f"drill-observer:{drill_token}",
            github_webhook_secret="",
        )
        port = hub.server_address[1]
        base_url = f"http://127.0.0.1:{port}"
        thread = threading.Thread(target=hub.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"{base_url}/healthz", timeout=5) as r_health:
                health = json.loads(r_health.read().decode("utf-8"))
            if health.get("status") not in ("healthy", "ok"):
                raise RuntimeError(f"Unexpected /healthz payload: {health}")

            with urllib.request.urlopen(f"{base_url}/openapi.json", timeout=5) as r_oas:
                oas = json.loads(r_oas.read().decode("utf-8"))
            if oas.get("openapi") != "3.1.0":
                raise RuntimeError("OpenAPI 3.1.0 check failed on restored Hub")

            req = urllib.request.Request(
                f"{base_url}/api/v1/projects",
                headers={"Authorization": f"Bearer {drill_token}"},
            )
            with urllib.request.urlopen(req, timeout=5) as r_proj:
                proj_payload = json.loads(r_proj.read().decode("utf-8"))
            api_projects = [p["project_id"] for p in proj_payload.get("projects", [])]

            target_pid = "corememory" if "corememory" in project_ids else (project_ids[0] if project_ids else "")
            brief_checked = False
            if target_pid:
                req_b = urllib.request.Request(
                    f"{base_url}/api/v1/brief/{target_pid}",
                    headers={"Authorization": f"Bearer {drill_token}"},
                )
                with urllib.request.urlopen(req_b, timeout=5) as r_brief:
                    brief_payload = json.loads(r_brief.read().decode("utf-8"))
                brief_checked = brief_payload.get("project_id") == target_pid
        finally:
            hub.shutdown()
            hub.server_close()

        # Verify static Brain Web HTML export from the restored database
        web_script = REPO_ROOT / "tools" / "brain_web.py"
        html_out = tmp_dir / "brain" / "index.html"
        proc = subprocess.run(
            [sys.executable, str(web_script), "--db", str(restored_db), "--out", str(html_out)],
            capture_output=True,
            text=True,
            check=True,
        )
        html_bytes = html_out.stat().st_size if html_out.is_file() else 0
        if html_bytes <= 1024:
            raise RuntimeError(f"Restored Brain Web HTML export too small ({html_bytes} B): {proc.stdout}")

        return {
            "status": "isolated_restore_verified",
            "backup_file": str(backup_file),
            "backup_sha256": _sha256_file(backup_file),
            "integrity_check": integrity,
            "foreign_key_issues": len(fk_issues),
            "ephemeral_port_tested": port,
            "counts": counts,
            "projects_verified": api_projects,
            "brief_endpoint_ok": brief_checked,
            "brain_web_export_bytes": html_bytes,
            "verified_at": datetime.now(timezone.utc).isoformat(),
        }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="CoreMemory online backup & isolated restore verifier")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_bak = sub.add_parser("backup", help="Create a hot online SQLite backup")
    p_bak.add_argument("--db", default="data/corememory.db")
    p_bak.add_argument("--backup-dir", default="data/backups")
    p_bak.add_argument("--label", default="")
    p_bak.add_argument("--retain", type=int, default=14)

    p_ver = sub.add_parser("verify", help="Verify a backup file in an isolated temp Hub + Brain Web environment")
    p_ver.add_argument("--backup", required=True)

    p_drl = sub.add_parser("drill", help="Create an online backup and verify isolated restoration end-to-end")
    p_drl.add_argument("--db", default="data/corememory.db")
    p_drl.add_argument("--backup-dir", default="data/backups")
    p_drl.add_argument("--label", default="drill")
    p_drl.add_argument("--retain", type=int, default=14)

    args = ap.parse_args(argv)
    if args.cmd == "backup":
        out = create_online_backup(Path(args.db), Path(args.backup_dir), label=args.label, retain=args.retain)
    elif args.cmd == "verify":
        out = verify_isolated_restore(Path(args.backup))
    else:
        bak = create_online_backup(Path(args.db), Path(args.backup_dir), label=args.label, retain=args.retain)
        ver = verify_isolated_restore(Path(bak["backup_file"]))
        tenant_backups: list[dict[str, Any]] = []
        tenants_dir = Path(args.db).parent / "tenants"
        if tenants_dir.is_dir():
            t_bak_root = Path(args.backup_dir) / "tenants"
            for t_db in sorted(tenants_dir.glob("*.db")):
                t_name = t_db.stem
                t_bak = create_online_backup(
                    t_db, t_bak_root / t_name, label=args.label, retain=args.retain
                )
                tenant_backups.append(
                    {"tenant_id": t_name, "backup_file": t_bak["backup_file"], "counts": t_bak["counts"]}
                )
        out = {
            "status": "drill_passed",
            "backup": bak,
            "restore_verification": ver,
            "tenant_backups": tenant_backups,
        }

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
