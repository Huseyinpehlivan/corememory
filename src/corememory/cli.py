"""Command-line interface for CoreMemory local engine and MCP server.

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .attach import attach_project
from .graph_indexer import GraphIndexer
from .hub_server import create_hub_server
from .mcp_server import create_mcp_server, default_db_path
from .local_body import DEFAULT_BODY_TOKENS, query_graph_local
from .meta import attribution_line, metadata_dict
from .store import BrainStore
from .sync_client import HybridSyncClient
from .visualizer import export_brain_html


def _print_json(data: Any) -> None:
    sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="corememory",
        description=attribution_line(),
    )
    parser.add_argument(
        "--db",
        default="",
        help="Path to SQLite database (defaults to COREMEMORY_DB or ./data/corememory.db)",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=attribution_line(),
    )

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("about", help="Show CoreMemory license, author, and domain metadata")
    sub.add_parser("selftest", help="Run zero-dependency built-in self-test (ideal for VPS preflight)")
    sub.add_parser("mcp", help="Start the CoreMemory stdio MCP server")

    p_idx = sub.add_parser("index", help="Index a codebase with zero-token Tree-sitter skeleton parser")
    p_idx.add_argument("project_id")
    p_idx.add_argument("path")
    p_idx.add_argument("--force", action="store_true")
    p_idx.add_argument("--ignore", action="append", default=[])

    p_attach = sub.add_parser(
        "attach",
        help="Onboard an existing project in one step (index + AI instruction files + optional Hub sync)",
    )
    p_attach.add_argument("path", nargs="?", default=".")
    p_attach.add_argument("--project-id", default="")
    p_attach.add_argument("--target", action="append", default=[])
    p_attach.add_argument("--ignore", action="append", default=[])
    p_attach.add_argument("--no-docs", action="store_true")
    p_attach.add_argument("--no-sync", action="store_true")
    p_attach.add_argument("--force", action="store_true")
    p_attach.add_argument("--url", default="")
    p_attach.add_argument("--token", default="")

    p_brief = sub.add_parser("brief", help="Fetch compact session handoff brief and security alerts")
    p_brief.add_argument("project_id")
    p_brief.add_argument("--branch", default="main")
    p_brief.add_argument("--commit", default="")
    p_brief.add_argument("--agent", default="")

    p_graph = sub.add_parser("graph", help="Inspect symbol slice, blast radius, and attached rules")
    p_graph.add_argument("project_id")
    p_graph.add_argument("target")
    p_graph.add_argument("--mode", default="impact", choices=["impact", "neighbors", "full"])
    p_graph.add_argument("--depth", type=int, default=2)
    p_graph.add_argument("--body", action="store_true", help="Add local source text (never synced)")
    p_graph.add_argument("--max-tokens", type=int, default=DEFAULT_BODY_TOKENS)

    p_rec = sub.add_parser("record", help="Record an idempotent handoff, decision, error, or task")
    p_rec.add_argument("project_id")
    p_rec.add_argument("--type", required=True, choices=["handoff", "decision", "error", "task"])
    p_rec.add_argument("--title", required=True)
    p_rec.add_argument("--summary", required=True)
    p_rec.add_argument("--branch", default="main")
    p_rec.add_argument("--commit", default="")
    p_rec.add_argument("--agent", default="cli")
    p_rec.add_argument("--next-step", default="")
    p_rec.add_argument("--verify", default="not_run", choices=["passed", "failed", "not_run"])
    p_rec.add_argument("--verify-cmd", default="")
    p_rec.add_argument("--event-id", default="")
    p_rec.add_argument("--supersedes", default="")
    p_rec.add_argument("--target", action="append", default=[])

    p_sec_rec = sub.add_parser("security-record", help="Attach a security scan note or guardrail to code")
    p_sec_rec.add_argument("project_id")
    p_sec_rec.add_argument("--path", required=True)
    p_sec_rec.add_argument("--symbol", default="")
    p_sec_rec.add_argument("--commit", default="")
    p_sec_rec.add_argument("--scanner", default="manual-audit")
    p_sec_rec.add_argument("--severity", default="info", choices=["info", "low", "medium", "high", "critical"])
    p_sec_rec.add_argument("--status", default="guard", choices=["clean", "open", "mitigated", "guard"])
    p_sec_rec.add_argument("--guard-rule", default="")
    p_sec_rec.add_argument("--note", default="")
    p_sec_rec.add_argument("--local-detail", default="")
    p_sec_rec.add_argument("--scan-id", default="")

    p_sec_delta = sub.add_parser("security-delta", help="List only unscanned or modified functions since last scan")
    p_sec_delta.add_argument("project_id")

    p_lease = sub.add_parser("lease", help="Acquire or release a concurrent multi-agent work lease")
    p_lease.add_argument("project_id")
    p_lease.add_argument("--branch", default="main")
    p_lease.add_argument("--agent", required=True)
    p_lease.add_argument("--scope", required=True)
    p_lease.add_argument("--action", default="acquire", choices=["acquire", "release"])
    p_lease.add_argument("--note", default="")
    p_lease.add_argument("--ttl", type=int, default=30)

    p_recall = sub.add_parser("recall", help="Search project decisions, errors, security notes, and symbols")
    p_recall.add_argument("project_id")
    p_recall.add_argument("query")
    p_recall.add_argument("--kind", default="all")
    p_recall.add_argument("--limit", type=int, default=6)

    p_vis = sub.add_parser("visualize", help="Export offline interactive HTML5 Software Brain Map")
    p_vis.add_argument("project_id")
    p_vis.add_argument("--out", default="data/brain-map.html")

    p_out = sub.add_parser("outbox", help="Inspect sanitized hybrid VPS sync outbox entries")
    p_out.add_argument("--project", default="")
    p_out.add_argument("--limit", type=int, default=25)

    p_hub = sub.add_parser("hub", help="Start CoreMemory Hybrid VPS Hub HTTP server (default 127.0.0.1:3015)")
    p_hub.add_argument("--host", default="127.0.0.1")
    p_hub.add_argument("--port", type=int, default=3015)

    p_push = sub.add_parser("sync-push", help="Push pending sanitized local outbox & skeleton graph to VPS Hub")
    p_push.add_argument("--project", default="")
    p_push.add_argument("--url", default="")
    p_push.add_argument("--token", default="")
    p_push.add_argument("--no-skeleton", action="store_true")

    p_rbrief = sub.add_parser("remote-brief", help="Fetch project brief from remote VPS Hub")
    p_rbrief.add_argument("project_id")
    p_rbrief.add_argument("--branch", default="main")
    p_rbrief.add_argument("--commit", default="")
    p_rbrief.add_argument("--url", default="")
    p_rbrief.add_argument("--token", default="")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    db_path = Path(args.db) if args.db else default_db_path()

    if args.command == "about":
        _print_json(metadata_dict())
        return 0

    if args.command == "selftest":
        import tempfile
        import threading

        with tempfile.TemporaryDirectory() as tmpdir:
            tpath = Path(tmpdir)
            local_db = tpath / "local.db"
            hub_db = tpath / "hub.db"
            with BrainStore(local_db) as st:
                st.record_event(
                    "selftest",
                    event_type="handoff",
                    event_id="st-01",
                    title="VPS selftest handoff",
                    summary="Verify secret scrub api_key=sk-test-123456789012345678",
                    next_step="Ready for production",
                    verification_status="passed",
                )
            hub = create_hub_server(
                host="127.0.0.1",
                port=0,
                db_path=hub_db,
                writer_tokens="writer:st_w_tok",
                reader_tokens="hermes-observer:st_r_tok",
            )
            port = hub.server_address[1]
            th = threading.Thread(target=hub.serve_forever, daemon=True)
            th.start()
            try:
                w_cli = HybridSyncClient(hub_url=f"http://127.0.0.1:{port}", token="st_w_tok")
                with BrainStore(local_db) as st:
                    w_cli.push_pending(st, project_id="selftest", include_skeleton=False)
                r_cli = HybridSyncClient(hub_url=f"http://127.0.0.1:{port}", token="st_r_tok")
                brief = r_cli.fetch_remote_brief("selftest")
                assert "sk-test-" not in json.dumps(brief), "Secret scrubber failed"
                assert brief["latest_handoff"]["event_id"] == "st-01", "Handoff sync failed"
            finally:
                hub.shutdown()
                hub.server_close()
        _print_json({"status": "selftest_passed", **metadata_dict()})
        return 0

    if args.command == "mcp":
        server = create_mcp_server(db_path)
        server.run()
        return 0

    if args.command == "hub":
        srv = create_hub_server(host=args.host, port=args.port, db_path=db_path)
        sys.stdout.write(
            f"{attribution_line()}\nCoreMemory Hub listening on http://{args.host}:{args.port}\n"
        )
        sys.stdout.flush()
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            srv.server_close()
        return 0

    if args.command == "remote-brief":
        client = HybridSyncClient(hub_url=args.url or None, token=args.token or None)
        _print_json(
            client.fetch_remote_brief(
                args.project_id, branch=args.branch, current_commit=args.commit
            )
        )
        return 0

    with BrainStore(db_path) as store:
        if args.command == "index":
            res = GraphIndexer(store).index_project(
                args.project_id,
                args.path,
                force=args.force,
                ignored_dirs=set(args.ignore) if args.ignore else None,
            )
            _print_json(res)
        elif args.command == "attach":
            res = attach_project(
                store,
                args.path,
                project_id=args.project_id,
                targets=args.target or None,
                write_docs=not args.no_docs,
                sync_hub=not args.no_sync,
                force_index=args.force,
                ignored_dirs=set(args.ignore) if args.ignore else None,
                hub_url=args.url,
                token=args.token,
            )
            _print_json(res)
        elif args.command == "brief":
            _print_json(
                store.get_brief(
                    args.project_id,
                    branch=args.branch,
                    current_commit=args.commit,
                    requesting_agent=args.agent,
                )
            )
        elif args.command == "graph":
            _print_json(
                query_graph_local(
                    store,
                    args.project_id,
                    args.target,
                    mode=args.mode,
                    depth=args.depth,
                    include_body=args.body,
                    max_tokens=args.max_tokens,
                )
            )
        elif args.command == "record":
            _print_json(
                store.record_event(
                    args.project_id,
                    event_type=args.type,
                    title=args.title,
                    summary=args.summary,
                    branch=args.branch,
                    commit_ref=args.commit,
                    agent_id=args.agent,
                    next_step=args.next_step,
                    verification_status=args.verify,
                    verification_cmd=args.verify_cmd,
                    event_id=args.event_id or None,
                    supersedes_id=args.supersedes,
                    touched_targets=args.target,
                )
            )
        elif args.command == "security-record":
            _print_json(
                store.record_security_scan(
                    args.project_id,
                    rel_path=args.path,
                    symbol_name=args.symbol,
                    scanned_commit=args.commit,
                    scanner=args.scanner,
                    severity=args.severity,
                    status=args.status,
                    guard_rule=args.guard_rule,
                    public_note=args.note,
                    local_exploit_detail=args.local_detail,
                    scan_id=args.scan_id or None,
                )
            )
        elif args.command == "security-delta":
            _print_json(store.delta_security_targets(args.project_id))
        elif args.command == "lease":
            _print_json(
                store.manage_lease(
                    args.project_id,
                    branch=args.branch,
                    agent_id=args.agent,
                    target_scope=args.scope,
                    action=args.action,
                    note=args.note,
                    ttl_minutes=args.ttl,
                )
            )
        elif args.command == "recall":
            _print_json(store.recall(args.project_id, args.query, kind=args.kind, limit=args.limit))
        elif args.command == "visualize":
            _print_json(export_brain_html(store, args.project_id, args.out))
        elif args.command == "outbox":
            _print_json(store.list_outbox(project_id=args.project or None, limit=args.limit))
        elif args.command == "sync-push":
            client = HybridSyncClient(hub_url=args.url or None, token=args.token or None)
            _print_json(
                client.push_pending(
                    store,
                    project_id=args.project or None,
                    include_skeleton=not args.no_skeleton,
                )
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
