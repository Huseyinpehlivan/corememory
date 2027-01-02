from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from corememory.hub_server import TenantRegistryStore
from corememory.store import BrainStore

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import tenant_admin  # noqa: E402


def _run_admin(capsys, argv: list[str]) -> dict:
    rc = tenant_admin.main(argv)
    assert rc == 0
    captured = capsys.readouterr()
    return json.loads(captured.out)


def test_tenant_expiry_auto_suspend_renew_and_metrics(tmp_path: Path, capsys) -> None:
    data_dir = tmp_path / "data"
    past_iso = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    soon_iso = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()

    expired_out = _run_admin(
        capsys,
        [
            "--data-dir",
            str(data_dir),
            "create",
            "pilot-expired",
            "--plan",
            "starter",
            "--billing-status",
            "pilot",
            "--expires-at",
            past_iso,
        ],
    )
    writer_tok = expired_out["credentials_shown_once"]["writer_token"]

    _run_admin(
        capsys,
        [
            "--data-dir",
            str(data_dir),
            "create",
            "pilot-soon",
            "--plan",
            "starter",
            "--billing-status",
            "pilot",
            "--expires-at",
            soon_iso,
        ],
    )

    # Active before check-expiry --apply
    store_auth = TenantRegistryStore(data_dir)
    principal = store_auth.authenticate_token(writer_tok)
    assert principal is not None
    assert principal.tenant_id == "pilot-expired"
    assert principal.status == "active"

    # Dry-run detects both expired and expiring_soon without mutating status
    dry = _run_admin(capsys, ["--data-dir", str(data_dir), "check-expiry", "--warn-hours", "72"])
    assert dry["mode"] == "dry_run"
    assert dry["expired_count"] == 1
    assert dry["suspended_now"][0]["tenant_id"] == "pilot-expired"
    assert len(dry["expiring_soon"]) == 1
    assert dry["expiring_soon"][0]["tenant_id"] == "pilot-soon"

    # Apply suspends expired tenant and leaves pilot-soon active
    applied = _run_admin(capsys, ["--data-dir", str(data_dir), "check-expiry", "--apply", "--warn-hours", "72"])
    assert applied["mode"] == "apply"
    assert applied["expired_count"] == 1
    assert applied["active_count"] == 1
    assert applied["suspended_count"] == 1

    # Hub auth immediately sees suspended=True via mtime reload
    store_auth._last_mtime = -1.0  # force reload even within same filesystem mtime tick
    principal_after = store_auth.authenticate_token(writer_tok)
    assert principal_after is not None
    assert principal_after.status == "suspended"

    # Renew reactivates and extends expiry
    renewed = _run_admin(
        capsys,
        [
            "--data-dir",
            str(data_dir),
            "renew",
            "pilot-expired",
            "--days",
            "30",
            "--billing-status",
            "paid",
        ],
    )
    assert renewed["account_status"] == "active"
    assert renewed["billing_status"] == "paid"

    store_auth._last_mtime = -1.0
    principal_resumed = store_auth.authenticate_token(writer_tok)
    assert principal_resumed is not None
    assert principal_resumed.status == "active"

    # Pilot metrics counts HANDOFF events and computes time_to_first_handoff_seconds
    with BrainStore(data_dir / "tenants" / "pilot-expired.db") as bs:
        bs.ensure_project("demo-proj", display_name="Demo")
        bs.record_event(
            event_id="ev-handoff-1",
            project_id="demo-proj",
            event_type="handoff",
            title="First handoff",
            summary="Done",
            agent_id="codex",
        )

    metrics = _run_admin(capsys, ["--data-dir", str(data_dir), "pilot-metrics"])
    by_id = {row["tenant_id"]: row for row in metrics["tenants"]}
    assert by_id["pilot-expired"]["handoff_count"] == 1
    assert by_id["pilot-expired"]["total_events"] == 1
    assert by_id["pilot-expired"]["time_to_first_handoff_seconds"] is not None
    assert by_id["pilot-soon"]["handoff_count"] == 0
    assert by_id["pilot-soon"]["time_to_first_handoff_seconds"] is None
