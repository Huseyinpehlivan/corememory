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

from .graph_indexer import GraphIndexer
from .mcp_server import create_mcp_server, default_db_path
from .meta import attribution_line, metadata_dict
from .store import BrainStore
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
    sub.add_parser("mcp", help="Start the CoreMemory stdio MCP server")

    p_idx = sub.add_parser("index", help="Index a codebase with zero-token Tree-sitter skeleton parser")
    p_idx.add_argument("project_id")
    p_idx.add_argument("path")
    p_idx.add_argument("--force", action="store_true")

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

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    db_path = Path(args.db) if args.db else default_db_path()

    if args.command == "about":
        _print_json(metadata_dict())
        return 0

    if args.command == "mcp":
        server = create_mcp_server(db_path)
        server.run()
        return 0

    with BrainStore(db_path) as store:
        if args.command == "index":
            res = GraphIndexer(store).index_project(args.project_id, args.path, force=args.force)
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
                store.query_graph(args.project_id, args.target, mode=args.mode, depth=args.depth)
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

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
