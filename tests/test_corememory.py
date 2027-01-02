"""Offline verification test suite for CoreMemory.

Covers all scenarios in docs/DENEME.md plus Tree-sitter code skeleton graphs,
secret scrubbing boundaries (K01), security scan delta detection, concurrent
multi-agent work leases (K09), offline HTML brain visualization, CLI, and MCP.

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import json
from pathlib import Path

from corememory import AUTHOR_NAME, GITHUB_URL, LICENSE_NAME, PRIMARY_URL, VERSION
from corememory.cli import main as cli_main
from corememory.graph_indexer import GraphIndexer
from corememory.mcp_server import create_mcp_server
from corememory.scrubber import scrub_payload, scrub_text
from corememory.store import BrainStore
from corememory.visualizer import export_brain_html


def test_metadata_and_license_attribution() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    license_text = (repo_root / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in license_text
    assert "Hüseyin Pehlivan" in license_text
    assert "pehlivancore.com" in license_text
    assert "huseyinpehlivan.com" in license_text
    assert "github.com/Huseyinpehlivan" in license_text
    assert AUTHOR_NAME == "Hüseyin Pehlivan"
    assert LICENSE_NAME == "MIT"
    assert "pehlivancore.com" in PRIMARY_URL
    assert "Huseyinpehlivan" in GITHUB_URL
    assert VERSION == "0.2.0"


def test_deneme_md_offline_handoff_scenarios(tmp_path: Path) -> None:
    """Verify all 5 acceptance scenarios defined in docs/DENEME.md."""
    db_file = tmp_path / "deneme.db"
    with BrainStore(db_file) as store:
        # Agent 1 records synthetic handoff ev-001 on demo-a / feature-search @ demo-001
        r1 = store.record_event(
            "demo-a",
            event_type="handoff",
            branch="feature-search",
            commit_ref="demo-001",
            event_id="ev-001",
            agent_id="claude-code",
            title="Aramada boş sorguyu ele al",
            summary="Normal sorgu geçti. Boş sorgu denenmedi.",
            next_step="Boş sorgu için test yaz",
            verification_status="not_run",
        )
        assert r1["status"] == "recorded"

        # Separate project demo-b must remain isolated
        store.record_event(
            "demo-b",
            event_type="handoff",
            branch="main",
            commit_ref="demo-b-100",
            event_id="ev-b01",
            agent_id="codex",
            title="Fatura dışa aktarma",
            summary="CSV dışa aktarma tamamlandı.",
            next_step="PDF şablonunu doğrula",
            verification_status="passed",
        )

        # Check 1: Same project, same version -> next step is clear and not stale
        brief_same = store.get_brief(
            "demo-a", branch="feature-search", current_commit="demo-001"
        )
        assert brief_same["is_stale"] is False
        assert brief_same["latest_handoff"]["next_step"] == "Boş sorgu için test yaz"

        # Check 2: Different project -> demo-a records never leak into demo-b
        brief_b = store.get_brief("demo-b", branch="main", current_commit="demo-b-100")
        assert brief_b["latest_handoff"]["event_id"] == "ev-b01"
        recall_b = store.recall("demo-b", "Boş sorgu")
        assert recall_b == []

        # Check 3: Different version (demo-002) -> stale summary flagged automatically
        brief_stale = store.get_brief(
            "demo-a", branch="feature-search", current_commit="demo-002"
        )
        assert brief_stale["is_stale"] is True
        assert "commit_mismatch" in brief_stale["stale_reason"]

        # Check 4: Recording the exact same event_id twice -> single record kept
        r_dup = store.record_event(
            "demo-a",
            event_type="handoff",
            branch="feature-search",
            commit_ref="demo-001",
            event_id="ev-001",
            agent_id="claude-code",
            title="Aramada boş sorguyu ele al",
            summary="Tekrar gönderim denemesi",
            next_step="Boş sorgu için test yaz",
        )
        assert r_dup["status"] == "duplicate_ignored"
        cnt = store.conn.execute(
            "SELECT COUNT(*) AS c FROM memory_events WHERE project_id = 'demo-a'"
        ).fetchone()["c"]
        assert cnt == 1


def test_secret_scrubber_and_outbox_k01_boundary(tmp_path: Path) -> None:
    """Ensure credentials, home paths, and local exploit details never enter VPS outbox."""
    dirty = (
        "Connected postgres://admin:SuperSecret99!@db.internal:5432/app "
        "with OPENAI_API_KEY=sk-proj-1234567890abcdefghijklmno and "
        "token ghp_abcdefghijklmnopqrstuvwxyz123456 at C:\\Users\\alice\\project\\app.py"
    )
    cleaned, redactions = scrub_text(dirty)
    assert redactions >= 4
    assert "SuperSecret99!" not in cleaned
    assert "sk-proj-" not in cleaned
    assert "ghp_" not in cleaned
    assert "alice" not in cleaned
    assert "<USER_HOME>/" in cleaned

    payload, _ = scrub_payload(
        {
            "note": "webhook_secret=my_top_secret_hmac",
            "local_exploit_detail": "curl -X POST --data-binary @exploit_payload",
        },
        strip_local_only=True,
    )
    assert "local_exploit_detail" not in payload
    assert "my_top_secret_hmac" not in payload["note"]

    db_file = tmp_path / "k01.db"
    with BrainStore(db_file) as store:
        store.record_security_scan(
            "sec-demo",
            rel_path="src/webhook.py",
            symbol_name="verify_signature",
            severity="high",
            status="open",
            guard_rule="Always validate HMAC header; never log api_key=sk-live-999999999999999999",
            local_exploit_detail="LOCAL_ONLY_POC_PAYLOAD_DO_NOT_SYNC",
            scan_id="sec-001",
        )
        outbox = store.list_outbox("sec-demo")
        serialized = json.dumps(outbox)
        assert "LOCAL_ONLY_POC_PAYLOAD_DO_NOT_SYNC" not in serialized
        assert "sk-live-" not in serialized


def test_treesitter_graph_blast_radius_and_security_delta(tmp_path: Path) -> None:
    """Verify 0-token Tree-sitter indexing, slice extraction, blast radius, and delta security scan."""
    proj_dir = tmp_path / "sample_repo"
    (proj_dir / "src").mkdir(parents=True)
    (proj_dir / "tests").mkdir(parents=True)

    (proj_dir / "src" / "db.py").write_text(
        "def fetch_orders(limit: int = 10) -> list:\n"
        "    sql = 'SELECT id, total FROM orders LIMIT 10'\n"
        "    return [sql]\n",
        encoding="utf-8",
    )
    (proj_dir / "src" / "api.py").write_text(
        "from src.db import fetch_orders\n\n"
        "@app.post('/api/orders/sync')\n"
        "def sync_orders_endpoint(payload: dict) -> dict:\n"
        "    rows = fetch_orders(25)\n"
        "    return {'count': len(rows)}\n",
        encoding="utf-8",
    )
    (proj_dir / "src" / "client.ts").write_text(
        "export function triggerOrderSync(token: string) {\n"
        "  return sync_orders_endpoint(token);\n"
        "}\n",
        encoding="utf-8",
    )
    (proj_dir / "tests" / "test_api.py").write_text(
        "from src.api import sync_orders_endpoint\n\n"
        "def test_sync_orders():\n"
        "    assert sync_orders_endpoint({})['count'] == 1\n",
        encoding="utf-8",
    )

    db_file = tmp_path / "graph.db"
    with BrainStore(db_file) as store:
        indexer = GraphIndexer(store)
        stats1 = indexer.index_project("ikas-demo", proj_dir)
        assert stats1["files_indexed"] == 4
        assert stats1["symbols_indexed"] >= 4
        proj_row = store.conn.execute(
            "SELECT last_indexed_commit FROM projects WHERE project_id = 'ikas-demo'"
        ).fetchone()
        assert proj_row["last_indexed_commit"].startswith("tree-")

        # Second run without file changes skips all 4 files (0 ms incremental behavior)
        stats2 = indexer.index_project("ikas-demo", proj_dir)
        assert stats2["files_indexed"] == 0
        assert stats2["files_skipped_unchanged"] == 4

        # Attach architectural decision and security guardrail to fetch_orders
        store.record_event(
            "ikas-demo",
            event_type="decision",
            event_id="dec-01",
            title="Parameterized order queries",
            summary="Always enforce tenant scope when reading orders.",
            touched_targets=["src/db.py::fetch_orders"],
        )
        store.record_security_scan(
            "ikas-demo",
            rel_path="src/db.py",
            symbol_name="fetch_orders",
            severity="high",
            status="guard",
            guard_rule="Enforce parameterized SQL and merchant_id filter.",
            scan_id="sec-db-1",
        )
        store.record_security_scan(
            "ikas-demo",
            rel_path="src/api.py",
            symbol_name="sync_orders_endpoint",
            severity="medium",
            status="clean",
            guard_rule="HMAC verified.",
            scan_id="sec-api-1",
        )

        # Query blast radius of fetch_orders
        impact = store.query_graph("ikas-demo", "fetch_orders", mode="impact", depth=2)
        assert impact["matched"]
        assert "src/db.py:L1-L3" in impact["matched"][0]["slice"]
        upstream_names = {u["qualname"] for u in impact["upstream_impact"]}
        assert "src/api.py::sync_orders_endpoint" in upstream_names
        assert "tests/test_api.py::test_sync_orders" in upstream_names
        downstream_names = {d["qualname"] for d in impact["downstream_deps"]}
        assert "table::orders" in downstream_names
        assert "table::src" not in downstream_names
        gov_kinds = {g["kind"] for g in impact["governance_and_security"]}
        assert "decision" in gov_kinds
        assert "security" in gov_kinds

        # Supersede decision dec-01 with dec-02 -> dec-01 disappears from active governance
        store.record_event(
            "ikas-demo",
            event_type="decision",
            event_id="dec-02",
            supersedes_id="dec-01",
            title="Strict cursor pagination on orders",
            summary="Use cursor pagination and merchant_id scope.",
            touched_targets=["src/db.py::fetch_orders"],
        )
        impact_after = store.query_graph("ikas-demo", "fetch_orders")
        gov_titles = [g["title"] for g in impact_after["governance_and_security"] if g["kind"] == "decision"]
        assert any("dec-02" in t for t in gov_titles)
        assert not any("dec-01" in t for t in gov_titles)

        # Modify ONLY src/db.py and verify delta security scan skips unchanged sync_orders_endpoint
        (proj_dir / "src" / "db.py").write_text(
            "def fetch_orders(limit: int = 50, merchant_id: str = '') -> list:\n"
            "    sql = 'SELECT id, total FROM orders WHERE merchant_id = ?'\n"
            "    return [sql]\n",
            encoding="utf-8",
        )
        indexer.index_project("ikas-demo", proj_dir)
        delta = store.delta_security_targets("ikas-demo")
        assert delta["unchanged_skipped_count"] >= 1
        mod_names = [m["qualname"] for m in delta["modified_needs_rescan"]]
        assert "src/db.py::fetch_orders" in mod_names
        assert "src/api.py::sync_orders_endpoint" not in mod_names

        # Export standalone offline HTML Brain Map
        html_out = tmp_path / "brain-map.html"
        vis_meta = export_brain_html(store, "ikas-demo", html_out)
        assert vis_meta["node_count"] >= 6
        html_body = html_out.read_text(encoding="utf-8")
        assert "pehlivancore.com" in html_body
        assert "huseyinpehlivan.com" in html_body
        assert "github.com/Huseyinpehlivan" in html_body


def test_concurrent_work_leases_and_cli_mcp(tmp_path: Path) -> None:
    """Verify multi-agent work lease collision warnings, CLI subcommands, and MCP server setup."""
    db_file = tmp_path / "leases.db"
    with BrainStore(db_file) as store:
        l1 = store.manage_lease(
            "global-app",
            branch="feat/auth",
            agent_id="hermes-worker",
            target_scope="src/auth",
            note="Updating token refresh",
        )
        assert l1["status"] == "acquired"

        # Another agent touching src/auth/jwt.py gets an immediate collision warning
        l2 = store.manage_lease(
            "global-app",
            branch="feat/auth",
            agent_id="claude-code",
            target_scope="src/auth/jwt.py",
            note="Editing JWT claims",
        )
        assert l2["status"] == "acquired_with_conflict_warning"
        assert l2["conflicts"][0]["agent_id"] == "hermes-worker"

        # Brief requested by antigravity lists both active concurrent agents
        brief = store.get_brief("global-app", branch="feat/auth", requesting_agent="antigravity")
        assert len(brief["concurrent_work_leases"]) == 2

    # CLI end-to-end smoke check
    rc = cli_main(["--db", str(db_file), "about"])
    assert rc == 0

    # Static Brain Web exporter check (zero external dependencies)
    import subprocess
    import sys

    web_out = tmp_path / "brain_web" / "index.html"
    repo_root = Path(__file__).resolve().parents[1]
    proc = subprocess.run(
        [sys.executable, str(repo_root / "tools" / "brain_web.py"), "--db", str(db_file), "--out", str(web_out)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert '"status": "written"' in proc.stdout
    assert "Yazılım Beyni Grafı" in web_out.read_text(encoding="utf-8")

    # MCP server instantiation check (gracefully skipped on minimal zero-dep Hub venvs)
    import importlib.util

    if importlib.util.find_spec("mcp") is not None:
        mcp_srv = create_mcp_server(db_file)
        assert mcp_srv is not None


def test_hybrid_vps_hub_sync_rbac_and_github_webhook(tmp_path: Path) -> None:
    """Verify end-to-end Monster PC -> VPS Hub sync, read-only Hermes observer RBAC, and GitHub HMAC webhook."""
    import hashlib
    import hmac
    import threading
    import urllib.error
    import urllib.request

    from corememory.hub_server import create_hub_server
    from corememory.sync_client import HybridSyncClient

    local_db = tmp_path / "monster_local.db"
    vps_db = tmp_path / "hermes_vps.db"

    sample_repo = tmp_path / "mini_proj"
    sample_repo.mkdir()
    (sample_repo / "service.py").write_text(
        "def process_payment(amount: int) -> bool:\n    return amount > 0\n",
        encoding="utf-8",
    )

    with BrainStore(local_db) as lstore:
        GraphIndexer(lstore).index_project("pay-core", sample_repo)
        lstore.record_event(
            "pay-core",
            event_type="handoff",
            branch="main",
            commit_ref="abc1234",
            event_id="ev-sync-1",
            agent_id="antigravity",
            title="Payment validation ready",
            summary="Positive amount check added with api_key=sk-secret-999999999999999999",
            next_step="Add refund edge-case test",
            verification_status="passed",
            touched_targets=["service.py::process_payment"],
        )
        lstore.record_security_scan(
            "pay-core",
            rel_path="service.py",
            symbol_name="process_payment",
            severity="critical",
            status="guard",
            guard_rule="Enforce integer cents and idempotency key",
            local_exploit_detail="LOCAL_EXPLOIT_TRACE_NEVER_LEAVE_PC",
            scan_id="sec-pay-1",
        )

    hub = create_hub_server(
        host="127.0.0.1",
        port=0,
        db_path=vps_db,
        writer_tokens="antigravity:tok_writer_test_123",
        reader_tokens="hermes-observer:tok_reader_test_456",
        github_webhook_secret="gh_hook_secret_789",
    )
    port = hub.server_address[1]
    base_url = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=hub.serve_forever, daemon=True)
    thread.start()

    try:
        # 1. Monster PC pushes outbox + zero-code skeleton graph to VPS Hub
        writer_client = HybridSyncClient(hub_url=base_url, token="tok_writer_test_123")
        with BrainStore(local_db) as lstore:
            sync_res = writer_client.push_pending(lstore, project_id="pay-core")
            assert sync_res["status"] == "synced"
            assert sync_res["hub_response"]["skeleton_nodes_upserted"] >= 2

            # Re-pushing after sync has 0 pending items (no duplicate explosion)
            sync_again = writer_client.push_pending(lstore, project_id="pay-core", include_skeleton=False)
            assert sync_again["status"] == "nothing_to_sync"

        # 2. Read-only Hermes Observer reads brief & blast-radius graph while Monster PC DB is closed!
        observer_client = HybridSyncClient(hub_url=base_url, token="tok_reader_test_456")
        remote_brief = observer_client.fetch_remote_brief("pay-core", branch="main", current_commit="abc1234")
        assert remote_brief["is_stale"] is False
        assert remote_brief["latest_handoff"]["next_step"] == "Add refund edge-case test"
        assert "sk-secret-" not in json.dumps(remote_brief)

        remote_graph = observer_client.fetch_remote_graph("pay-core", "process_payment")
        assert remote_graph["matched"]
        assert "service.py:L1-L2" in remote_graph["matched"][0]["slice"]

        # Confirm local_exploit_detail NEVER arrived on VPS database
        with BrainStore(vps_db) as rstore:
            sec_row = rstore.conn.execute(
                "SELECT local_exploit_detail, guard_rule FROM security_scans WHERE scan_id = 'sec-pay-1'"
            ).fetchone()
            assert sec_row["local_exploit_detail"] == ""
            assert "idempotency" in sec_row["guard_rule"]

        # 3. Read-only Hermes Observer MUST receive 403 Forbidden if attempting to push/write
        denied_code = 0
        try:
            observer_client._request("POST", "/api/v1/sync/push", {"items": []})
        except urllib.error.HTTPError as exc:
            denied_code = exc.code
        assert denied_code == 403

        # 4. HMAC-verified GitHub push webhook updates VPS commit state
        gh_body = json.dumps(
            {
                "ref": "refs/heads/main",
                "after": "def567890123456",
                "repository": {"name": "pay-core", "html_url": "https://github.com/Huseyinpehlivan/pay-core"},
                "head_commit": {"message": "Add refund handler"},
            }
        ).encode("utf-8")
        sig = "sha256=" + hmac.new(b"gh_hook_secret_789", gh_body, hashlib.sha256).hexdigest()
        req = urllib.request.Request(
            f"{base_url}/api/v1/webhook/github",
            data=gh_body,
            headers={"Content-Type": "application/json", "X-Hub-Signature-256": sig},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            hook_data = json.loads(resp.read().decode("utf-8"))
            assert hook_data["status"] == "webhook_processed"

        # 5. OpenAPI 3.1.0 endpoint (for ChatGPT Actions) + projects list + single record endpoint
        with urllib.request.urlopen(f"{base_url}/openapi.json", timeout=5) as resp:
            oas = json.loads(resp.read().decode("utf-8"))
            assert oas["openapi"] == "3.1.0"
            assert "/api/v1/brief/{project_id}" in oas["paths"]

        proj_list = observer_client._request("GET", "/api/v1/projects")
        assert any(p["project_id"] == "pay-core" for p in proj_list["projects"])

        rec_direct = writer_client._request(
            "POST",
            "/api/v1/record/pay-core",
            {
                "event_type": "decision",
                "title": "ChatGPT remote decision",
                "summary": "Enforce idempotency headers on checkout",
            },
        )
        assert rec_direct["status"] == "recorded"

        # 6. Online hot backup & isolated temp Hub + Brain Web restore drill
        import subprocess
        import sys

        repo_root = Path(__file__).resolve().parents[1]
        drill_proc = subprocess.run(
            [
                sys.executable,
                str(repo_root / "tools" / "backup_restore.py"),
                "drill",
                "--db",
                str(vps_db),
                "--backup-dir",
                str(tmp_path / "backups"),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        drill_json = json.loads(drill_proc.stdout)
        assert drill_json["status"] == "drill_passed"
        assert drill_json["restore_verification"]["integrity_check"] == "ok"
        assert "pay-core" in drill_json["restore_verification"]["projects_verified"]

        # 7. Reproducible Phase 04 A/B token benchmark check
        bench_db = tmp_path / "bench.db"
        with BrainStore(bench_db) as bstore:
            GraphIndexer(bstore).index_project("corememory", repo_root)
            bstore.record_event(
                "corememory",
                event_type="handoff",
                branch="main",
                commit_ref=bstore.conn.execute(
                    "SELECT last_indexed_commit FROM projects WHERE project_id = 'corememory'"
                ).fetchone()["last_indexed_commit"],
                title="Benchmark seed",
                summary="Seed handoff for benchmark verification",
                next_step="Run token benchmark",
                verification_status="passed",
            )
        bench_proc = subprocess.run(
            [
                sys.executable,
                str(repo_root / "tools" / "token_benchmark.py"),
                "--db",
                str(bench_db),
                "--aho-dir",
                str(tmp_path / "nonexistent_aho"),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        bench_json = json.loads(bench_proc.stdout)
        assert bench_json["status"] == "benchmark_completed"
        assert bench_json["all_suites_accurate"] is True
        assert bench_json["overall_net_token_savings_pct"] > 80.0

        # 8. Managed VPS Multi-Tenant Space isolation, hot-reload, quota, and client connect wizard
        t_create = subprocess.run(
            [
                sys.executable,
                str(repo_root / "tools" / "tenant_admin.py"),
                "--data-dir",
                str(vps_db.parent),
                "create",
                "acme-team",
                "--name",
                "Acme Software",
                "--max-projects",
                "1",
                "--hub-url",
                base_url,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        t_info = json.loads(t_create.stdout)
        t_writer_tok = t_info["credentials_shown_once"]["writer_token"]
        t_reader_tok = t_info["credentials_shown_once"]["reader_token"]

        # Ensure raw tokens are NEVER stored in registry.json (only SHA-256 hashes)
        reg_raw = (vps_db.parent / "tenants" / "registry.json").read_text(encoding="utf-8")
        assert t_writer_tok not in reg_raw
        assert t_reader_tok not in reg_raw

        # Customer connects with 1-command connect_agents.py (hot-reloaded by running Hub without restart!)
        fake_home = tmp_path / "customer_home"
        (fake_home / ".cursor").mkdir(parents=True)
        conn_proc = subprocess.run(
            [
                sys.executable,
                str(repo_root / "tools" / "connect_agents.py"),
                "--url",
                base_url,
                "--env-file",
                str(fake_home / ".env"),
                "--token-stdin",
                "--auto-wire",
                "--home-dir",
                str(fake_home),
            ],
            input=t_writer_tok + "\n",
            capture_output=True,
            text=True,
            check=True,
        )
        conn_info = json.loads(conn_proc.stdout)
        assert conn_info["tenant_id"] == "acme-team"
        assert "cursor" in conn_info["auto_wired_agents"]

        # Physical isolation check: Acme sees 0 projects (never sees owner's 'pay-core')
        acme_writer = HybridSyncClient(hub_url=base_url, token=t_writer_tok)
        acme_reader = HybridSyncClient(hub_url=base_url, token=t_reader_tok)
        assert acme_reader._request("GET", "/api/v1/projects")["projects"] == []

        # Acme records 1st project -> allowed; owner still does not see Acme's project
        acme_writer._request(
            "POST",
            "/api/v1/record/acme-crm",
            {"event_type": "handoff", "title": "Init CRM", "summary": "Isolated tenant project"},
        )
        assert len(acme_reader._request("GET", "/api/v1/projects")["projects"]) == 1
        owner_projects = {p["project_id"] for p in observer_client._request("GET", "/api/v1/projects")["projects"]}
        assert "acme-crm" not in owner_projects

        # Quota check: Acme has max_projects=1, so 2nd project is rejected with 403
        quota_code = 0
        try:
            acme_writer._request(
                "POST",
                "/api/v1/record/acme-second-app",
                {"event_type": "handoff", "title": "Over quota", "summary": "Should be blocked"},
            )
        except urllib.error.HTTPError as exc:
            quota_code = exc.code
        assert quota_code == 403

        # Instant suspend check without restarting Hub
        subprocess.run(
            [
                sys.executable,
                str(repo_root / "tools" / "tenant_admin.py"),
                "--data-dir",
                str(vps_db.parent),
                "suspend",
                "acme-team",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        susp_code = 0
        try:
            acme_reader._request("GET", "/api/v1/projects")
        except urllib.error.HTTPError as exc:
            susp_code = exc.code
        assert susp_code == 403
    finally:
        hub.shutdown()
        hub.server_close()
