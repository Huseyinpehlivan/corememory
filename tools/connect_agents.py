#!/usr/bin/env python3
"""One-command client onboarding wizard for Open-Source & Managed VPS CoreMemory users.

Pairs a developer's local CoreMemory clone with either their own self-hosted VPS
or an isolated space allocated on Pehlivan Core's Managed Hub, verifies live
authentication and quota via `/api/v1/whoami`, writes `.env` (`0600`), and
optionally auto-registers the local `corememory` MCP server in detected coding
agents (Claude Code, OpenAI Codex, Cursor).

Usage:
    python tools/connect_agents.py --url https://memory.pehlivancore.com --auto-wire

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from corememory.sync_client import HybridSyncClient  # noqa: E402


def _write_env_file(env_path: Path, hub_url: str, token: str) -> None:
    content = (
        "# CoreMemory Local-to-Hub Sync Configuration (never commit)\n"
        f"COREMEMORY_HUB_URL={hub_url}\n"
        f"COREMEMORY_HUB_TOKEN={token}\n"
    )
    env_path.write_text(content, encoding="utf-8")
    try:
        os.chmod(env_path, 0o600)
    except OSError:
        pass


def auto_wire_local_agents(
    *,
    home_dir: Path | None = None,
    python_exe: str | None = None,
) -> list[str]:
    """Register `corememory` stdio MCP entry into detected agent config files under `home_dir`."""
    home = home_dir or Path.home()
    py_cmd = python_exe or sys.executable
    src_str = str((REPO_ROOT / "src").resolve())
    db_str = str((REPO_ROOT / "data" / "corememory.db").resolve())
    wired: list[str] = []

    mcp_entry = {
        "command": py_cmd,
        "args": ["-m", "corememory", "mcp"],
        "env": {
            "PYTHONPATH": src_str,
            "COREMEMORY_DB": db_str,
        },
    }

    # 1. Claude Code (~/.claude.json)
    claude_json = home / ".claude.json"
    if claude_json.is_file():
        try:
            data = json.loads(claude_json.read_text(encoding="utf-8"))
            servers = data.setdefault("mcpServers", {})
            if "corememory" not in servers:
                shutil.copy2(claude_json, claude_json.with_suffix(".json.corememory.bak"))
                servers["corememory"] = mcp_entry
                claude_json.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            wired.append("claude-code")
        except Exception:
            pass

    # 2. Cursor (~/.cursor/mcp.json)
    cursor_dir = home / ".cursor"
    if cursor_dir.is_dir():
        cursor_mcp = cursor_dir / "mcp.json"
        try:
            data = json.loads(cursor_mcp.read_text(encoding="utf-8")) if cursor_mcp.is_file() else {}
            servers = data.setdefault("mcpServers", {})
            if "corememory" not in servers:
                if cursor_mcp.is_file():
                    shutil.copy2(cursor_mcp, cursor_mcp.with_suffix(".json.corememory.bak"))
                servers["corememory"] = mcp_entry
                cursor_mcp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            wired.append("cursor")
        except Exception:
            pass

    # 3. OpenAI Codex (~/.codex/config.toml)
    codex_toml = home / ".codex" / "config.toml"
    if codex_toml.is_file():
        try:
            raw = codex_toml.read_text(encoding="utf-8")
            if "[mcp_servers.corememory]" not in raw:
                shutil.copy2(codex_toml, codex_toml.with_suffix(".toml.corememory.bak"))
                py_esc = py_cmd.replace("\\", "\\\\")
                src_esc = src_str.replace("\\", "\\\\")
                db_esc = db_str.replace("\\", "\\\\")
                block = (
                    "\n[mcp_servers.corememory]\n"
                    f'command = "{py_esc}"\n'
                    'args = ["-m", "corememory", "mcp"]\n'
                    "tool_timeout_sec = 120\n\n"
                    "[mcp_servers.corememory.env]\n"
                    f'PYTHONPATH = "{src_esc}"\n'
                    f'COREMEMORY_DB = "{db_esc}"\n'
                )
                codex_toml.write_text(raw.rstrip() + "\n" + block, encoding="utf-8")
            wired.append("codex")
        except Exception:
            pass

    return wired


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Connect local coding agents to a CoreMemory Hub space")
    ap.add_argument("--url", default="https://memory.pehlivancore.com", help="CoreMemory Hub URL")
    ap.add_argument("--env-file", default=str(REPO_ROOT / ".env"), help="Target .env path")
    ap.add_argument("--token-stdin", action="store_true", help="Read Bearer token from stdin (for scripts/tests)")
    ap.add_argument("--auto-wire", action="store_true", help="Auto-register corememory MCP in detected local agents")
    ap.add_argument("--home-dir", default="", help="Optional home directory override for agent detection")
    args = ap.parse_args(argv)

    hub_url = args.url.strip().rstrip("/")
    if args.token_stdin:
        token = sys.stdin.readline().strip()
    else:
        token = getpass.getpass(f"CoreMemory Bearer Token ({hub_url}): ").strip()

    if not token:
        raise SystemExit("Token boş bırakılamaz.")

    client = HybridSyncClient(hub_url=hub_url, token=token)
    profile: dict[str, Any] = client._request("GET", "/api/v1/whoami")

    env_path = Path(args.env_file)
    _write_env_file(env_path, hub_url, token)

    wired_agents: list[str] = []
    if args.auto_wire:
        home_override = Path(args.home_dir) if args.home_dir else None
        wired_agents = auto_wire_local_agents(home_dir=home_override)

    print(
        json.dumps(
            {
                "status": "connected",
                "hub_url": hub_url,
                "tenant_id": profile.get("tenant_id", "default"),
                "agent_id": profile.get("agent_id", ""),
                "can_write": profile.get("can_write", False),
                "quotas": {
                    "projects": f"{profile.get('current_projects', 0)}/{profile.get('max_projects', 0) or 'unlimited'}",
                    "nodes": f"{profile.get('current_nodes', 0)}/{profile.get('max_nodes', 0) or 'unlimited'}",
                },
                "env_written": str(env_path),
                "auto_wired_agents": wired_agents,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
