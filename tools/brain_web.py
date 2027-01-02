#!/usr/bin/env python3
"""CoreMemory Brain Web — password-protected static graph site generator.

Reads the hub SQLite database (read-only) and writes a single self-contained
HTML file (zero CDN, zero external JS) that renders the 3-pillar graph:
code skeleton, bi-temporal handoff/decision memory, and security guardrails.

Usage:
    python3 tools/brain_web.py --db data/corememory.db --out data/brain/index.html

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

COLORS = {
    "symbol": "#38bdf8",
    "file": "#818cf8",
    "doc": "#94a3b8",
    "table": "#f59e0b",
    "endpoint": "#fb923c",
    "handoff": "#34d399",
    "decision": "#2dd4bf",
    "security": "#f43f5e",
}


def build_payload(db_path: Path) -> dict:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    projects_meta = [
        {
            "id": r["project_id"],
            "commit": r["last_indexed_commit"] or "",
        }
        for r in conn.execute(
            "SELECT project_id, last_indexed_commit FROM projects ORDER BY project_id"
        )
    ]
    projects = [p["id"] for p in projects_meta]
    project_commits = {p["id"]: p["commit"] for p in projects_meta}
    nodes = []
    idx = {}
    for r in conn.execute(
        """SELECT node_id, project_id, kind, qualname, rel_path, signature,
                  start_line, end_line
           FROM nodes ORDER BY project_id, kind, qualname"""
    ):
        idx[r["node_id"]] = len(nodes)
        nodes.append(
            [
                r["node_id"],
                r["project_id"],
                r["kind"],
                r["qualname"] or "",
                r["rel_path"] or "",
                r["start_line"] or 0,
                r["end_line"] or 0,
                (r["signature"] or "")[:220],
            ]
        )
    edges = []
    for r in conn.execute("SELECT src_id, dst_id, relation FROM edges"):
        s = idx.get(r["src_id"])
        t = idx.get(r["dst_id"])
        if s is not None and t is not None and s != t:
            edges.append([s, t, r["relation"]])
    scans = [
        {
            "scan_id": r["scan_id"],
            "project": r["project_id"],
            "rel_path": r["rel_path"],
            "symbol": r["symbol_name"] or "",
            "severity": r["severity"],
            "status": r["status"],
            "rule": r["guard_rule"] or r["public_note"] or "",
            "commit": r["scanned_commit"] or "",
        }
        for r in conn.execute(
            "SELECT scan_id, project_id, rel_path, symbol_name, severity, status, guard_rule, "
            "public_note, scanned_commit FROM security_scans "
            "WHERE status NOT IN ('mitigated', 'superseded')"
        )
    ]
    events = [
        {
            "event_id": r["event_id"],
            "project": r["project_id"],
            "type": r["event_type"],
            "title": r["title"],
            "summary": (r["summary"] or "")[:240],
            "agent": r["agent_id"],
            "commit": r["commit_ref"] or "",
            "branch": r["branch"] or "",
            "verify": r["verification_status"] or "",
            "when": (r["created_at"] or "")[:16].replace("T", " "),
        }
        for r in conn.execute(
            "SELECT event_id, project_id, event_type, title, summary, agent_id, commit_ref, "
            "branch, verification_status, created_at FROM memory_events "
            "WHERE status = 'active' "
            "ORDER BY created_at DESC LIMIT 80"
        )
    ]
    conn.close()
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "projects": projects,
        "project_commits": project_commits,
        "nodes": nodes,
        "edges": edges,
        "scans": scans,
        "events": events,
        "colors": COLORS,
    }


HTML_TEMPLATE = r"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CoreMemory · Yazılım Beyni Grafı</title>
<style>
  :root {
    --bg: #07090e;
    --bg-elev: rgba(13, 17, 26, 0.84);
    --surface: #0d111a;
    --surface2: #131926;
    --surface3: #1a2233;
    --line: rgba(148, 163, 184, 0.12);
    --line-strong: rgba(148, 163, 184, 0.24);
    --text: #f1f5f9;
    --text-dim: #94a3b8;
    --text-muted: #64748b;
    --accent: #38bdf8;
    --amber: #f59e0b;
    --teal: #2dd4bf;
    --ok: #34d399;
    --danger: #f43f5e;
    --indigo: #818cf8;
    --radius: 12px;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0; height: 100%; background: var(--bg); color: var(--text);
    font-family: Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    -webkit-font-smoothing: antialiased;
    overflow: hidden;
  }
  ::-webkit-scrollbar { width: 6px; height: 6px; }
  ::-webkit-scrollbar-track { background: transparent; }
  ::-webkit-scrollbar-thumb { background: rgba(148, 163, 184, 0.2); border-radius: 99px; }
  ::-webkit-scrollbar-thumb:hover { background: rgba(148, 163, 184, 0.35); }

  #app { display: flex; height: 100%; width: 100%; position: relative; }
  #stage {
    position: relative; flex: 1; min-width: 0;
    background:
      radial-gradient(circle at 42% 38%, rgba(56, 189, 248, 0.07), transparent 55%),
      radial-gradient(circle at 75% 75%, rgba(45, 212, 191, 0.05), transparent 50%),
      var(--bg);
  }
  canvas { display: block; width: 100%; height: 100%; cursor: grab; }
  canvas.dragging { cursor: grabbing; }
  canvas.pointer { cursor: pointer; }

  /* Floating Top Command Bar */
  header {
    position: absolute; top: 14px; left: 16px; right: 16px;
    padding: 8px 12px;
    display: flex; gap: 8px; align-items: center; flex-wrap: wrap;
    background: var(--bg-elev);
    backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px);
    border: 1px solid var(--line);
    border-radius: 14px;
    box-shadow: 0 12px 36px rgba(0, 0, 0, 0.45);
    z-index: 20;
  }
  .brand {
    display: flex; align-items: center; gap: 10px;
    padding-right: 10px; border-right: 1px solid var(--line);
  }
  .brand-mark {
    width: 28px; height: 28px; border-radius: 8px;
    background: linear-gradient(135deg, rgba(56,189,248,0.22), rgba(45,212,191,0.18));
    border: 1px solid rgba(56,189,248,0.4);
    display: grid; place-items: center; color: var(--accent);
    box-shadow: 0 0 16px rgba(56,189,248,0.18);
  }
  .brand-text { line-height: 1.15; }
  .brand-title {
    font-weight: 700; font-size: 12.5px; letter-spacing: 0.08em;
    text-transform: uppercase; color: var(--text);
    display: flex; align-items: center; gap: 6px;
  }
  .pulse-dot {
    width: 6px; height: 6px; border-radius: 50%; background: var(--ok);
    box-shadow: 0 0 8px var(--ok); display: inline-block;
  }
  .brand-sub { font-size: 10.5px; color: var(--text-dim); font-weight: 400; }

  select, input[type=search], .btn {
    background: rgba(19, 25, 38, 0.85); color: var(--text);
    border: 1px solid var(--line); border-radius: 9px;
    padding: 6px 10px; font-size: 12px; outline: none;
    transition: border-color 0.15s, background 0.15s, box-shadow 0.15s;
  }
  select:hover, .btn:hover { border-color: var(--line-strong); background: var(--surface3); }
  select:focus, input[type=search]:focus {
    border-color: var(--accent);
    box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.18);
  }
  .btn { cursor: pointer; display: inline-flex; align-items: center; gap: 6px; font-weight: 500; user-select: none; }
  .btn.on {
    border-color: rgba(56, 189, 248, 0.45);
    background: rgba(56, 189, 248, 0.12);
    color: var(--text);
  }
  .btn-dot { width: 7px; height: 7px; border-radius: 50%; display: inline-block; }

  .seg-group {
    display: inline-flex; gap: 4px; padding: 3px;
    background: rgba(7, 9, 14, 0.55); border: 1px solid var(--line); border-radius: 10px;
  }
  .seg-group .btn { border: none; background: transparent; padding: 4px 9px; border-radius: 7px; color: var(--text-dim); }
  .seg-group .btn.on { background: var(--surface3); color: var(--text); box-shadow: 0 1px 4px rgba(0,0,0,0.3); }

  /* Search + Live Command Palette Dropdown */
  .search-wrap { position: relative; flex: 0 1 240px; min-width: 170px; }
  .search-wrap input[type=search] { width: 100%; padding-left: 28px; padding-right: 36px; }
  .search-ico {
    position: absolute; left: 9px; top: 50%; transform: translateY(-50%);
    color: var(--text-muted); pointer-events: none;
  }
  .kbd {
    position: absolute; right: 8px; top: 50%; transform: translateY(-50%);
    font-size: 10px; color: var(--text-muted); border: 1px solid var(--line);
    border-radius: 4px; padding: 1px 5px; pointer-events: none;
    font-family: ui-monospace, Menlo, Consolas, monospace;
  }
  #search-drop {
    position: absolute; top: calc(100% + 6px); left: 0; width: 340px; max-width: 85vw;
    max-height: 320px; overflow-y: auto;
    background: rgba(13, 17, 26, 0.96); backdrop-filter: blur(16px);
    border: 1px solid var(--line-strong); border-radius: 11px;
    box-shadow: 0 16px 40px rgba(0, 0, 0, 0.6);
    display: none; z-index: 40; padding: 5px;
  }
  #search-drop.open { display: block; }
  .s-item {
    display: flex; align-items: center; gap: 8px; width: 100%;
    text-align: left; background: transparent; border: none; color: var(--text);
    padding: 7px 9px; border-radius: 8px; cursor: pointer; font-size: 12px;
  }
  .s-item:hover, .s-item.active { background: var(--surface3); }
  .s-dot { width: 8px; height: 8px; border-radius: 50%; flex: 0 0 8px; }
  .s-main { flex: 1; min-width: 0; }
  .s-name { font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .s-sub { font-size: 10.5px; color: var(--text-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .s-badge {
    font-size: 10px; padding: 2px 6px; border-radius: 99px;
    background: rgba(255,255,255,0.05); color: var(--text-dim); border: 1px solid var(--line);
  }

  .spacer { flex: 1; }

  /* Bottom Canvas Controls & Telemetry HUD */
  .canvas-controls {
    position: absolute; left: 16px; bottom: 16px;
    display: flex; gap: 8px; align-items: center; flex-wrap: wrap;
    z-index: 15; pointer-events: none;
  }
  .canvas-controls > * { pointer-events: auto; }
  .ctrl-bar {
    display: inline-flex; gap: 2px; padding: 3px;
    background: var(--bg-elev); backdrop-filter: blur(12px);
    border: 1px solid var(--line); border-radius: 10px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.4);
  }
  .ctrl-bar .btn { border: none; background: transparent; padding: 5px 8px; border-radius: 7px; color: var(--text-dim); font-size: 12px; }
  .ctrl-bar .btn:hover { background: var(--surface3); color: var(--text); }
  .ctrl-bar .btn.on { background: rgba(56, 189, 248, 0.16); color: var(--accent); }

  #hud {
    display: inline-flex; gap: 12px; align-items: center; flex-wrap: wrap;
    font-size: 11px; color: var(--text-dim);
    background: var(--bg-elev); backdrop-filter: blur(12px);
    padding: 6px 12px; border: 1px solid var(--line); border-radius: 10px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.4);
  }
  #hud b { color: var(--text); font-weight: 600; font-family: ui-monospace, Menlo, monospace; }

  /* Right Inspector Sidebar */
  aside {
    width: 380px; flex: 0 0 380px;
    background: var(--surface);
    border-left: 1px solid var(--line);
    display: flex; flex-direction: column; overflow: hidden;
    z-index: 18;
  }
  .kpi-grid {
    display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px;
    padding: 14px 16px; border-bottom: 1px solid var(--line);
    background: linear-gradient(180deg, rgba(19, 25, 38, 0.65), transparent);
  }
  .kpi {
    background: var(--surface2); border: 1px solid var(--line); border-radius: 10px;
    padding: 8px 9px; text-align: left;
  }
  .kpi b {
    display: block; font-size: 15px; font-weight: 700; color: var(--text);
    font-variant-numeric: tabular-nums;
  }
  .kpi span { font-size: 10px; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.06em; }
  .kpi.k-dec b { color: var(--teal); }
  .kpi.k-sec b { color: var(--danger); }

  .tabs {
    display: flex; gap: 4px; padding: 8px 16px 0; border-bottom: 1px solid var(--line);
    background: var(--surface);
  }
  .tab {
    background: transparent; border: none; border-bottom: 2px solid transparent;
    color: var(--text-muted); font-size: 12px; font-weight: 600;
    padding: 7px 10px 9px; cursor: pointer; transition: color 0.15s, border-color 0.15s;
  }
  .tab:hover { color: var(--text); }
  .tab.active { color: var(--accent); border-bottom-color: var(--accent); }

  #detail { flex: 1; overflow-y: auto; padding: 14px 16px 24px; }

  .sec-title {
    font-size: 10.5px; letter-spacing: 0.1em; text-transform: uppercase;
    color: var(--text-muted); font-weight: 700; margin: 14px 0 8px;
    display: flex; align-items: center; justify-content: space-between;
  }
  .sec-title:first-child { margin-top: 2px; }

  .card {
    background: var(--surface2); border: 1px solid var(--line);
    border-radius: 10px; padding: 10px 12px; margin-bottom: 8px;
  }
  .guard-card {
    background: rgba(244, 63, 94, 0.08);
    border: 1px solid rgba(244, 63, 94, 0.28);
    border-radius: 10px; padding: 9px 11px; margin-bottom: 8px;
    font-size: 11.5px; line-height: 1.45;
  }
  .guard-head { display: flex; align-items: center; justify-content: space-between; gap: 6px; margin-bottom: 4px; }
  .guard-head b { color: #fda4af; font-size: 11.5px; }
  .sev-pill {
    font-size: 9.5px; text-transform: uppercase; letter-spacing: 0.06em;
    padding: 1px 6px; border-radius: 99px;
    background: rgba(244, 63, 94, 0.2); color: #fda4af; border: 1px solid rgba(244, 63, 94, 0.35);
  }

  /* Graphiti-style Temporal Timeline */
  .timeline { position: relative; padding-left: 16px; margin-top: 6px; }
  .timeline::before {
    content: ""; position: absolute; left: 5px; top: 6px; bottom: 6px;
    width: 1px; background: var(--line-strong);
  }
  .tl-item {
    position: relative; margin-bottom: 12px; padding: 9px 11px;
    background: var(--surface2); border: 1px solid var(--line); border-radius: 10px;
    transition: border-color 0.15s;
  }
  .tl-item:hover { border-color: var(--line-strong); }
  .tl-dot {
    position: absolute; left: -15px; top: 13px; width: 9px; height: 9px;
    border-radius: 50%; background: var(--ok); border: 2px solid var(--surface);
    box-shadow: 0 0 8px rgba(52, 211, 153, 0.45);
  }
  .tl-item.decision .tl-dot { background: var(--teal); box-shadow: 0 0 8px rgba(45, 212, 191, 0.5); }
  .tl-item.error .tl-dot { background: var(--danger); box-shadow: 0 0 8px rgba(244, 63, 94, 0.5); }
  .tl-top { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin-bottom: 4px; }
  .tl-type {
    font-size: 9.5px; font-weight: 700; letter-spacing: 0.06em; padding: 1px 6px;
    border-radius: 5px; background: rgba(52, 211, 153, 0.15); color: var(--ok);
  }
  .tl-item.decision .tl-type { background: rgba(45, 212, 191, 0.15); color: var(--teal); }
  .tl-item.error .tl-type { background: rgba(244, 63, 94, 0.15); color: #fda4af; }
  .tl-title { font-size: 12px; font-weight: 600; color: var(--text); line-height: 1.35; }
  .tl-sum { font-size: 11.5px; color: var(--text-dim); margin-top: 4px; line-height: 1.45; }
  .tl-meta {
    display: flex; gap: 6px; flex-wrap: wrap; margin-top: 6px;
    font-size: 10.5px; color: var(--text-muted);
  }
  .meta-tag {
    background: rgba(255, 255, 255, 0.04); border: 1px solid var(--line);
    border-radius: 5px; padding: 1px 6px;
  }

  /* Interactive Legend & Relation Breakdown */
  .legend-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
  .leg-btn {
    display: flex; align-items: center; justify-content: space-between;
    background: var(--surface2); border: 1px solid var(--line); border-radius: 8px;
    padding: 7px 9px; cursor: pointer; color: var(--text-dim); font-size: 11.5px;
    transition: all 0.15s;
  }
  .leg-btn:hover { border-color: var(--line-strong); color: var(--text); }
  .leg-btn.off { opacity: 0.42; }
  .leg-left { display: flex; align-items: center; gap: 7px; min-width: 0; }
  .leg-left i { width: 8px; height: 8px; border-radius: 50%; flex: 0 0 8px; }
  .leg-cnt { font-family: ui-monospace, Menlo, monospace; font-size: 10.5px; color: var(--text-muted); }

  .rel-row { display: flex; align-items: center; gap: 8px; font-size: 11.5px; margin-bottom: 7px; }
  .rel-name { width: 110px; font-family: ui-monospace, Menlo, monospace; font-size: 11px; color: var(--text-dim); overflow: hidden; text-overflow: ellipsis; }
  .rel-bar-bg { flex: 1; height: 6px; background: var(--surface3); border-radius: 99px; overflow: hidden; }
  .rel-bar { height: 100%; border-radius: 99px; background: var(--accent); }
  .rel-cnt { width: 42px; text-align: right; font-family: ui-monospace, Menlo, monospace; font-size: 11px; color: var(--text-muted); }

  /* Node Inspector */
  .back-btn {
    display: inline-flex; align-items: center; gap: 6px;
    background: var(--surface2); border: 1px solid var(--line); color: var(--text-dim);
    border-radius: 8px; padding: 5px 10px; font-size: 11.5px; cursor: pointer; margin-bottom: 12px;
  }
  .back-btn:hover { color: var(--text); border-color: var(--line-strong); }
  .chip {
    display: inline-flex; align-items: center; gap: 5px;
    padding: 3px 9px; border-radius: 99px; font-size: 11px; font-weight: 500;
    border: 1px solid var(--line); background: var(--surface2); color: var(--text-dim); margin: 0 6px 6px 0;
  }
  .node-title { font-size: 14px; font-weight: 600; color: var(--text); word-break: break-word; line-height: 1.4; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 11.5px; }
  .slice-box {
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    background: var(--surface2); border: 1px solid var(--line); border-radius: 8px;
    padding: 7px 10px; margin-top: 6px;
  }
  .slice-box span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--accent); }
  .copy-btn {
    background: var(--surface3); border: 1px solid var(--line); color: var(--text-dim);
    border-radius: 6px; padding: 3px 8px; font-size: 10.5px; cursor: pointer; flex: 0 0 auto;
  }
  .copy-btn:hover { color: var(--text); border-color: var(--accent); }
  .sig-box {
    background: #090d14; border: 1px solid var(--line); border-radius: 8px;
    padding: 9px 10px; margin-top: 6px; color: #cbd5e1;
    white-space: pre-wrap; word-break: break-word; line-height: 1.45;
  }
  .nbr {
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    width: 100%; text-align: left; background: var(--surface2);
    border: 1px solid var(--line); color: var(--text);
    border-radius: 8px; padding: 7px 10px; margin-bottom: 5px; font-size: 11.5px; cursor: pointer;
    transition: border-color 0.12s, background 0.12s;
  }
  .nbr:hover { border-color: var(--accent); background: var(--surface3); }
  .nbr-left { display: flex; align-items: center; gap: 7px; min-width: 0; }
  .nbr-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .nbr-rel {
    font-size: 10px; font-family: ui-monospace, Menlo, monospace;
    color: var(--text-muted); flex: 0 0 auto;
    background: rgba(255,255,255,0.04); padding: 1px 6px; border-radius: 5px;
  }
  .empty { color: var(--text-dim); font-size: 12px; line-height: 1.55; margin-bottom: 10px; }

  @media (max-width: 920px) {
    #app { flex-direction: column; }
    aside { width: 100%; flex: 0 0 46%; border-left: none; border-top: 1px solid var(--line); }
    header { top: 8px; left: 8px; right: 8px; padding: 7px 9px; }
    .brand-sub { display: none; }
  }
</style>
</head>
<body>
<div id="app">
  <div id="stage">
    <canvas id="c"></canvas>

    <header>
      <div class="brand">
        <div class="brand-mark">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1">
            <circle cx="12" cy="5" r="2.5"/><circle cx="5" cy="18" r="2.5"/><circle cx="19" cy="18" r="2.5"/>
            <path d="M10.8 7.2L6.2 15.8M13.2 7.2l4.6 8.6M7.5 18h9"/>
          </svg>
        </div>
        <div class="brand-text">
          <div class="brand-title">CoreMemory <span class="pulse-dot"></span></div>
          <div class="brand-sub" data-i18n="subtitle">Yazılım Beyni Grafı</div>
        </div>
      </div>

      <select id="project" aria-label="Project"></select>

      <div class="search-wrap">
        <svg class="search-ico" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <circle cx="11" cy="11" r="7"/><path d="M21 21l-4.35-4.35"/>
        </svg>
        <input id="search" type="search" placeholder="Sembol, dosya, karar ara..." autocomplete="off">
        <span class="kbd">/</span>
        <div id="search-drop"></div>
      </div>

      <div class="seg-group">
        <button class="btn on" data-layer="code"><span class="btn-dot" style="background:#38bdf8"></span><span data-i18n="layer_code">Kod Grafı</span></button>
        <button class="btn on" data-layer="memory"><span class="btn-dot" style="background:#2dd4bf"></span><span data-i18n="layer_mem">Hafıza</span></button>
        <button class="btn on" data-layer="security"><span class="btn-dot" style="background:#f43f5e"></span><span data-i18n="layer_sec">Kalkan</span></button>
      </div>

      <button id="compact" class="btn on" style="display:none" data-i18n="compact">Özet Mod</button>
      <div class="spacer"></div>
      <button id="lang-btn" class="btn" title="TR / EN">TR</button>
    </header>

    <div class="canvas-controls">
      <div class="ctrl-bar">
        <button class="btn" id="z-in" title="Zoom In">+</button>
        <button class="btn" id="z-out" title="Zoom Out">−</button>
        <button class="btn" id="fit" data-i18n="fit">Sığdır</button>
        <button class="btn" id="freeze" data-i18n="pause">Duraklat</button>
        <button class="btn" id="relayout" data-i18n="relayout">Yenile</button>
      </div>
      <div id="hud">
        <span><span data-i18n="hud_nodes">düğüm</span> <b id="ncount">0</b></span>
        <span><span data-i18n="hud_edges">bağlantı</span> <b id="ecount">0</b></span>
        <span><span data-i18n="hud_zoom">ölçek</span> <b id="zoomv">1.0x</b></span>
        <span id="commit-hud"></span>
        <span id="gen"></span>
      </div>
    </div>
  </div>

  <aside>
    <div class="kpi-grid">
      <div class="kpi"><b id="s-nodes">0</b><span data-i18n="kpi_nodes">Düğüm</span></div>
      <div class="kpi"><b id="s-edges">0</b><span data-i18n="kpi_edges">Bağlantı</span></div>
      <div class="kpi k-dec"><b id="s-decisions">0</b><span data-i18n="kpi_dec">Karar</span></div>
      <div class="kpi k-sec"><b id="s-guards">0</b><span data-i18n="kpi_sec">Kalkan</span></div>
    </div>
    <div class="tabs" id="side-tabs">
      <button class="tab active" data-tab="overview" data-i18n="tab_overview">Zaman Çizelgesi</button>
      <button class="tab" data-tab="layers" data-i18n="tab_layers">Katmanlar & İlişkiler</button>
    </div>
    <div id="detail"></div>
  </aside>
</div>

<script id="data" type="application/json">__DATA__</script>
<script>
(function () {
  const D = JSON.parse(document.getElementById('data').textContent);
  const COLORS = D.colors;
  const NODES = D.nodes, EDGES = D.edges;

  const I18N = {
    tr: {
      subtitle: 'Yazılım Beyni Grafı',
      search_ph: 'Sembol, dosya, karar ara...',
      layer_code: 'Kod Grafı',
      layer_mem: 'Hafıza',
      layer_sec: 'Kalkan',
      compact: 'Özet Mod',
      all_nodes: 'Tüm Düğümler',
      all_projects: 'Tüm projeler',
      fit: 'Sığdır',
      pause: 'Duraklat',
      resume: 'Oynat',
      relayout: 'Yenile',
      hud_nodes: 'düğüm',
      hud_edges: 'bağlantı',
      hud_zoom: 'ölçek',
      kpi_nodes: 'Düğüm',
      kpi_edges: 'Bağlantı',
      kpi_dec: 'Karar',
      kpi_sec: 'Kalkan',
      tab_overview: 'Zaman Çizelgesi',
      tab_layers: 'Katmanlar & İlişkiler',
      hint: 'Bir düğüme tıklayın: satır aralığı, etki alanı (blast radius), ilişkiler ve bağlı güvenlik kalkanlarını inceleyin.',
      guards_title: 'Aktif Güvenlik Kalkanları',
      timeline_title: 'Olay & Karar Akışı',
      kinds_title: 'Düğüm Türleri (Filtrelemek için tıkla)',
      rels_title: 'İlişki Dağılımı',
      back: '← Zaman Çizelgesi',
      proj_kind: 'Proje & Tür',
      name: 'Sembol / Yol',
      slice: 'Tam Satır Aralığı',
      sig: 'İmza',
      blast: 'Etki Alanı',
      edges_word: 'bağlantı',
      incoming: 'Gelen Bağlantılar',
      outgoing: 'Giden Bağlantılar',
      copy: 'Kopyala',
      copied: 'Kopyalandı ✓',
      updated: 'güncelleme',
      kinds: {
        symbol: 'Fonksiyon / Sınıf', file: 'Dosya', doc: 'Doküman',
        table: 'SQL Tablo', endpoint: 'API Uç Noktası', handoff: 'İş Devri',
        decision: 'Mimari Karar', security: 'Güvenlik Kalkanı'
      }
    },
    en: {
      subtitle: 'Software Brain Graph',
      search_ph: 'Search symbol, file, decision...',
      layer_code: 'Code Graph',
      layer_mem: 'Memory',
      layer_sec: 'Guards',
      compact: 'Compact',
      all_nodes: 'All Nodes',
      all_projects: 'All projects',
      fit: 'Fit',
      pause: 'Pause',
      resume: 'Play',
      relayout: 'Re-layout',
      hud_nodes: 'nodes',
      hud_edges: 'edges',
      hud_zoom: 'zoom',
      kpi_nodes: 'Nodes',
      kpi_edges: 'Edges',
      kpi_dec: 'Decisions',
      kpi_sec: 'Guards',
      tab_overview: 'Timeline',
      tab_layers: 'Layers & Relations',
      hint: 'Click any node to inspect exact line slices, blast radius, callers/callees, and attached security guards.',
      guards_title: 'Active Security Guards',
      timeline_title: 'Bi-Temporal Episode Stream',
      kinds_title: 'Node Kinds (Click to toggle)',
      rels_title: 'Edge Relation Breakdown',
      back: '← Back to Timeline',
      proj_kind: 'Project & Kind',
      name: 'Symbol / Path',
      slice: 'Exact Slice',
      sig: 'Signature',
      blast: 'Blast Radius',
      edges_word: 'edges',
      incoming: 'Incoming',
      outgoing: 'Outgoing',
      copy: 'Copy',
      copied: 'Copied ✓',
      updated: 'updated',
      kinds: {
        symbol: 'Function / Class', file: 'File', doc: 'Document',
        table: 'SQL Table', endpoint: 'API Endpoint', handoff: 'Handoff',
        decision: 'Decision', security: 'Security Guard'
      }
    }
  };
  let lang = 'tr';
  const T = (k) => I18N[lang][k] || k;

  const KIND_GROUP = {
    symbol: 'code', file: 'code', doc: 'code', table: 'code', endpoint: 'code',
    handoff: 'memory', decision: 'memory', security: 'security'
  };
  const LAYER_ON = { code: true, memory: true, security: true };
  const KIND_OFF = {};
  let compactMode = true;
  let activeTab = 'overview';

  function projectNodeCount(p) {
    if (p === 'ALL') return NODES.length;
    let c = 0;
    for (let i = 0; i < NODES.length; i++) if (NODES[i][1] === p) c++;
    return c;
  }
  function isCompactActive() {
    return compactMode && (project === 'ALL' || projectNodeCount(project) > 800);
  }

  const REL_COLORS = {
    CALLS: '#38bdf8',
    IMPORTS: '#818cf8',
    READS_TABLE: '#f59e0b',
    WRITES_TABLE: '#fb923c',
    GOVERNS: '#2dd4bf',
    TOUCHED: '#34d399',
    GUARDS: '#f43f5e',
    TESTS: '#a78bfa'
  };
  function relColor(r) { return REL_COLORS[r] || '#64748b'; }

  // Per-project constellation centers when viewing ALL projects
  const PROJ_ANCHOR = {};
  D.projects.forEach((p, idx) => {
    const ang = (idx / Math.max(1, D.projects.length)) * Math.PI * 2 - Math.PI / 2;
    const rad = D.projects.length > 1 ? 440 : 0;
    PROJ_ANCHOR[p] = [Math.cos(ang) * rad, Math.sin(ang) * rad];
  });

  const canvas = document.getElementById('c');
  const ctx = canvas.getContext('2d');
  let W = 0, H = 0, DPR = Math.min(window.devicePixelRatio || 1, 2);
  function resize() {
    const r = canvas.getBoundingClientRect();
    W = r.width; H = r.height;
    canvas.width = Math.max(1, Math.floor(W * DPR));
    canvas.height = Math.max(1, Math.floor(H * DPR));
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  }
  window.addEventListener('resize', () => { resize(); scheduleDraw(); });

  // ---- Graph Adjacency & State -------------------------------------------
  const adj = NODES.map(() => []);
  const pairSeen = new Map();
  const edgeCurve = new Float32Array(EDGES.length);
  EDGES.forEach(([s, t, r], ei) => {
    adj[s].push([t, r, 1, ei]);
    adj[t].push([s, r, -1, ei]);
    const key = s < t ? `${s}:${t}` : `${t}:${s}`;
    const c = pairSeen.get(key) || 0;
    pairSeen.set(key, c + 1);
    edgeCurve[ei] = c === 0 ? 0 : (c % 2 === 1 ? 18 : -18) * Math.ceil(c / 2);
  });
  const deg = NODES.map((_, i) => adj[i].length);

  let project = 'ALL';
  const visible = new Uint8Array(NODES.length);
  const pos = new Float32Array(NODES.length * 2);
  const vel = new Float32Array(NODES.length * 2);
  let alpha = 1, simOn = true, paused = false;
  let view = { x: 0, y: 0, k: 1 };
  let targetView = null;
  let selected = -1, hover = -1, dragging = -1, panning = false, moved = false;
  let lastMouse = { x: 0, y: 0 };
  let labelNodes = [];
  let userZoomed = false;
  let pulsePhase = 0;

  function kindColor(k) { return COLORS[k] || '#38bdf8'; }
  function passesFilter(i) {
    const n = NODES[i];
    if (project !== 'ALL' && n[1] !== project) return false;
    const grp = KIND_GROUP[n[2]] || 'code';
    if (!LAYER_ON[grp]) return false;
    if (KIND_OFF[n[2]]) return false;
    if (isCompactActive()) {
      if ((n[2] === 'symbol' || n[2] === 'doc') && deg[i] < 4) return false;
    }
    return true;
  }

  function rebuild(reseed) {
    visible.fill(0);
    labelNodes = [];
    for (let i = 0; i < NODES.length; i++) {
      if (passesFilter(i)) { visible[i] = 1; labelNodes.push(i); }
    }
    let m = 0;
    for (let i = 0; i < NODES.length; i++) {
      if (!visible[i]) continue;
      if (reseed || (!pos[i * 2] && !pos[i * 2 + 1])) {
        const anchor = project === 'ALL' ? (PROJ_ANCHOR[NODES[i][1]] || [0, 0]) : [0, 0];
        const a = m * 2.399963, r = 24 * Math.sqrt(m + 1);
        pos[i * 2] = anchor[0] + Math.cos(a) * r;
        pos[i * 2 + 1] = anchor[1] + Math.sin(a) * r;
        vel[i * 2] = 0; vel[i * 2 + 1] = 0;
      }
      m++;
    }
    alpha = 1;
    if (!paused) simOn = true;
    updateCounts();
    if (selected < 0) renderSidebarHome();
    scheduleDraw();
  }

  function updateCounts() {
    let n = 0; for (let i = 0; i < NODES.length; i++) n += visible[i];
    let e = 0;
    for (const [s, t] of EDGES) if (visible[s] && visible[t]) e++;
    const totalP = projectNodeCount(project);
    document.getElementById('ncount').textContent = isCompactActive() ? `${n}/${totalP}` : n;
    document.getElementById('ecount').textContent = e;
    const decCount = D.events.filter(ev => ev.type === 'decision' && (project === 'ALL' || ev.project === project)).length;
    const guardCount = D.scans.filter(sc => sc.status === 'guard' && (project === 'ALL' || sc.project === project)).length;
    document.getElementById('s-nodes').textContent = n;
    document.getElementById('s-edges').textContent = e;
    document.getElementById('s-decisions').textContent = decCount;
    document.getElementById('s-guards').textContent = guardCount;

    const cHud = document.getElementById('commit-hud');
    const cRef = project !== 'ALL' ? (D.project_commits && D.project_commits[project]) : '';
    cHud.innerHTML = cRef ? `commit <b>${esc(cRef)}</b>` : '';

    const cBtn = document.getElementById('compact');
    const showCompactBtn = project === 'ALL' || totalP > 800;
    cBtn.style.display = showCompactBtn ? '' : 'none';
    cBtn.classList.toggle('on', compactMode);
    cBtn.textContent = compactMode ? T('compact') : T('all_nodes');
  }

  // ---- Force Simulation (Time-budgeted & capped per-cell) --------------
  const CELL = 128;
  function step() {
    if (!simOn || paused) return;
    const ids = [];
    for (let i = 0; i < NODES.length; i++) if (visible[i]) ids.push(i);
    const nVis = Math.max(1, ids.length);
    const grid = new Map();
    for (const i of ids) {
      const cx = Math.floor(pos[i * 2] / CELL), cy = Math.floor(pos[i * 2 + 1] / CELL);
      const key = cx + ':' + cy;
      let arr = grid.get(key); if (!arr) { arr = []; grid.set(key, arr); }
      if (arr.length < 24) arr.push(i);
    }
    const rep = (750 + 820 * Math.sqrt(nVis)) * alpha;
    const idealLen = 68 + Math.sqrt(nVis) * 7.5;
    const minD = 19;
    const maxCellChecks = nVis > 2000 ? 12 : 24;
    for (const i of ids) {
      const cx = Math.floor(pos[i * 2] / CELL), cy = Math.floor(pos[i * 2 + 1] / CELL);
      for (let gx = cx - 1; gx <= cx + 1; gx++) {
        for (let gy = cy - 1; gy <= cy + 1; gy++) {
          const arr = grid.get(gx + ':' + gy); if (!arr) continue;
          const lim = Math.min(arr.length, maxCellChecks);
          for (let ai = 0; ai < lim; ai++) {
            const j = arr[ai];
            if (j <= i) continue;
            let dx = pos[i * 2] - pos[j * 2], dy = pos[i * 2 + 1] - pos[j * 2 + 1];
            let d2 = dx * dx + dy * dy;
            if (d2 < 0.01) { dx = (i % 7) - 3.5; dy = (j % 7) - 3.5; d2 = dx * dx + dy * dy + 0.25; }
            if (d2 > CELL * CELL * 3) continue;
            const f = (rep / d2) * 0.0012;
            const fx = dx * f, fy = dy * f;
            vel[i * 2] += fx; vel[i * 2 + 1] += fy;
            vel[j * 2] -= fx; vel[j * 2 + 1] -= fy;
            if (d2 < minD * minD) {
              const d = Math.sqrt(d2) || 0.01;
              const push = (minD - d) * 0.45;
              const ux = dx / d, uy = dy / d;
              if (i !== dragging) { pos[i * 2] += ux * push; pos[i * 2 + 1] += uy * push; }
              if (j !== dragging) { pos[j * 2] -= ux * push; pos[j * 2 + 1] -= uy * push; }
            }
          }
        }
      }
      const anchor = project === 'ALL' ? (PROJ_ANCHOR[NODES[i][1]] || [0, 0]) : [0, 0];
      const grav = project === 'ALL' ? 0.0018 : 0.00028;
      vel[i * 2] -= (pos[i * 2] - anchor[0]) * grav * alpha;
      vel[i * 2 + 1] -= (pos[i * 2 + 1] - anchor[1]) * grav * alpha;
    }
    const k = 0.012 * alpha;
    for (let ei = 0; ei < EDGES.length; ei++) {
      const [s, t] = EDGES[ei];
      if (!visible[s] || !visible[t]) continue;
      const dx = pos[t * 2] - pos[s * 2], dy = pos[t * 2 + 1] - pos[s * 2 + 1];
      const d = Math.sqrt(dx * dx + dy * dy) || 0.01;
      const f = (d - idealLen) * k;
      vel[s * 2] += dx / d * f; vel[s * 2 + 1] += dy / d * f;
      vel[t * 2] -= dx / d * f; vel[t * 2 + 1] -= dy / d * f;
    }
    for (const i of ids) {
      if (i === dragging) { vel[i * 2] *= 0.5; vel[i * 2 + 1] *= 0.5; continue; }
      vel[i * 2] *= 0.85; vel[i * 2 + 1] *= 0.85;
      pos[i * 2] += vel[i * 2]; pos[i * 2 + 1] += vel[i * 2 + 1];
    }
    alpha *= (nVis > 1500 ? 0.972 : 0.99);
    if (alpha < 0.025) { simOn = false; if (!userZoomed) fit(true); }
    if (alpha < 0.65 && !userZoomed) fit(true);
  }

  function fit(soft, animate) {
    const xs = [], ys = [];
    for (let i = 0; i < NODES.length; i++) {
      if (!visible[i]) continue;
      xs.push(pos[i * 2]); ys.push(pos[i * 2 + 1]);
    }
    if (!xs.length) return;
    xs.sort((a, b) => a - b); ys.sort((a, b) => a - b);
    const q = (arr, f) => arr[Math.min(arr.length - 1, Math.max(0, Math.floor(f * (arr.length - 1))))];
    const minx = xs.length > 40 ? q(xs, 0.02) : xs[0];
    const maxx = xs.length > 40 ? q(xs, 0.98) : xs[xs.length - 1];
    const miny = ys.length > 40 ? q(ys, 0.02) : ys[0];
    const maxy = ys.length > 40 ? q(ys, 0.98) : ys[ys.length - 1];
    const pad = 76;
    const k = Math.max(0.14, Math.min(Math.min((W - pad * 2) / Math.max(1, maxx - minx), (H - pad * 2) / Math.max(1, maxy - miny)), 2.2));
    const tx = W / 2 - ((minx + maxx) / 2) * k;
    const ty = H / 2 - ((miny + maxy) / 2) * k;
    if (animate) {
      targetView = { x: tx, y: ty, k };
    } else {
      view.x = tx; view.y = ty; view.k = k; targetView = null;
    }
    if (!soft) userZoomed = false;
  }

  function toWorld(sx, sy) { return [(sx - view.x) / view.k, (sy - view.y) / view.k]; }

  // ---- Canvas Drawing (Graphiti Style, Batched) -------------------------
  function drawGrid() {
    const stepSize = 48 * view.k;
    if (stepSize < 24) return;
    const ox = ((view.x % stepSize) + stepSize) % stepSize;
    const oy = ((view.y % stepSize) + stepSize) % stepSize;
    ctx.fillStyle = 'rgba(148, 163, 184, 0.12)';
    ctx.beginPath();
    for (let x = ox; x < W; x += stepSize) {
      for (let y = oy; y < H; y += stepSize) {
        ctx.rect(x - 0.75, y - 0.75, 1.5, 1.5);
      }
    }
    ctx.fill();
  }

  function quadPt(x0, y0, cx, cy, x1, y1, t) {
    const mt = 1 - t;
    return [mt * mt * x0 + 2 * mt * t * cx + t * t * x1, mt * mt * y0 + 2 * mt * t * cy + t * t * y1];
  }

  function draw() {
    if (targetView) {
      view.x += (targetView.x - view.x) * 0.16;
      view.y += (targetView.y - view.y) * 0.16;
      view.k += (targetView.k - view.k) * 0.16;
      if (Math.abs(targetView.x - view.x) < 0.5 && Math.abs(targetView.y - view.y) < 0.5 && Math.abs(targetView.k - view.k) < 0.002) {
        view = targetView; targetView = null;
      }
    }
    pulsePhase = (pulsePhase + 0.014) % 1;

    ctx.clearRect(0, 0, W, H);
    drawGrid();

    ctx.save();
    ctx.translate(view.x, view.y);
    ctx.scale(view.k, view.k);

    const activeNode = selected >= 0 ? selected : hover;
    const activeAdj = new Set();
    if (activeNode >= 0) { for (const [j] of adj[activeNode]) activeAdj.add(j); }
    const nVis = labelNodes.length;
    const fastMode = nVis > 1200;

    // Constellation cluster halos in ALL mode
    if (project === 'ALL' && selected < 0) {
      ctx.font = `600 ${11 / view.k}px Inter, ui-sans-serif, system-ui, sans-serif`;
      ctx.textAlign = 'center';
      for (const p of D.projects) {
        const a = PROJ_ANCHOR[p];
        if (!a) continue;
        const grad = ctx.createRadialGradient(a[0], a[1], 10, a[0], a[1], 180);
        grad.addColorStop(0, 'rgba(56, 189, 248, 0.06)');
        grad.addColorStop(1, 'rgba(56, 189, 248, 0)');
        ctx.fillStyle = grad;
        ctx.beginPath(); ctx.arc(a[0], a[1], 180, 0, Math.PI * 2); ctx.fill();

        ctx.fillStyle = 'rgba(241, 245, 249, 0.45)';
        ctx.fillText(p.toUpperCase(), a[0], a[1] - 125);
      }
      ctx.textAlign = 'start';
    }

    // Batch-stroke all background edges in a single Canvas path (100x faster for 30k edges!)
    const focusEdges = [];
    if (selected < 0) {
      ctx.beginPath();
      ctx.strokeStyle = activeNode >= 0 ? 'rgba(148,163,184,0.06)' : (fastMode ? 'rgba(100,116,139,0.12)' : 'rgba(100,116,139,0.22)');
      ctx.lineWidth = 1 / view.k;
      for (let ei = 0; ei < EDGES.length; ei++) {
        const [s, t] = EDGES[ei];
        if (!visible[s] || !visible[t]) continue;
        if (activeNode >= 0 && (s === activeNode || t === activeNode)) { focusEdges.push(ei); continue; }
        const x0 = pos[s * 2], y0 = pos[s * 2 + 1];
        const x1 = pos[t * 2], y1 = pos[t * 2 + 1];
        const curve = fastMode ? 0 : edgeCurve[ei];
        ctx.moveTo(x0, y0);
        if (curve === 0) {
          ctx.lineTo(x1, y1);
        } else {
          const dx = x1 - x0, dy = y1 - y0, len = Math.hypot(dx, dy) || 1;
          ctx.quadraticCurveTo((x0 + x1) * 0.5 - (dy / len) * curve, (y0 + y1) * 0.5 + (dx / len) * curve, x1, y1);
        }
      }
      ctx.stroke();
    } else {
      for (const [, , , ei] of adj[selected]) {
        const [s, t] = EDGES[ei];
        if (visible[s] && visible[t]) focusEdges.push(ei);
      }
    }

    // Draw focused edges with colors, arrowheads, traveling pulse & labels
    const edgeLabels = [];
    for (const ei of focusEdges) {
      const [s, t, rel] = EDGES[ei];
      const x0 = pos[s * 2], y0 = pos[s * 2 + 1];
      const x1 = pos[t * 2], y1 = pos[t * 2 + 1];
      const dx = x1 - x0, dy = y1 - y0;
      const len = Math.hypot(dx, dy) || 1;
      const curve = edgeCurve[ei];
      const mx = (x0 + x1) * 0.5 - (dy / len) * curve;
      const my = (y0 + y1) * 0.5 + (dx / len) * curve;

      ctx.beginPath();
      ctx.moveTo(x0, y0);
      if (curve === 0) ctx.lineTo(x1, y1);
      else ctx.quadraticCurveTo(mx, my, x1, y1);
      ctx.strokeStyle = relColor(rel);
      ctx.globalAlpha = 0.88;
      ctx.lineWidth = 1.8 / view.k;
      ctx.stroke();

      const nr = Math.min(11, 3 + Math.sqrt(deg[t]) * 1.05);
      const endT = Math.max(0.2, 1 - (nr + 4) / len);
      const [ax, ay] = curve === 0
        ? [x0 + dx * endT, y0 + dy * endT]
        : quadPt(x0, y0, mx, my, x1, y1, endT);
      const ang = curve === 0 ? Math.atan2(dy, dx) : Math.atan2(y1 - my, x1 - mx);
      const ah = 6 / view.k;
      ctx.fillStyle = relColor(rel);
      ctx.beginPath();
      ctx.moveTo(ax, ay);
      ctx.lineTo(ax - ah * Math.cos(ang - 0.42), ay - ah * Math.sin(ang - 0.42));
      ctx.lineTo(ax - ah * Math.cos(ang + 0.42), ay - ah * Math.sin(ang + 0.42));
      ctx.closePath();
      ctx.fill();

      const [px, py] = curve === 0
        ? [x0 + dx * pulsePhase, y0 + dy * pulsePhase]
        : quadPt(x0, y0, mx, my, x1, y1, pulsePhase);
      ctx.beginPath();
      ctx.arc(px, py, 2.4 / view.k, 0, Math.PI * 2);
      ctx.fillStyle = '#f8fafc';
      ctx.fill();

      if (edgeLabels.length < 18) {
        const [lx, ly] = curve === 0 ? [(x0 + x1) * 0.5, (y0 + y1) * 0.5] : quadPt(x0, y0, mx, my, x1, y1, 0.5);
        edgeLabels.push([lx, ly, rel, relColor(rel)]);
      }
    }
    ctx.globalAlpha = 1;

    // Draw Nodes with soft halos (skip per-node gradients in fastMode except focus/special)
    for (let idx = 0; idx < nVis; idx++) {
      const i = labelNodes[idx];
      const inFocus = activeNode < 0 || i === activeNode || activeAdj.has(i);
      if (selected >= 0 && !inFocus) continue;

      const n = NODES[i];
      const x = pos[i * 2], y = pos[i * 2 + 1];
      const r = Math.min(11, 3 + Math.sqrt(deg[i]) * 1.05);
      const col = kindColor(n[2]);
      const dim = activeNode >= 0 && !inFocus;

      if (!dim && (i === selected || i === hover || n[2] === 'security' || n[2] === 'decision' || (!fastMode && deg[i] >= 6))) {
        const glowR = r * (i === selected ? 3.2 : 2.3);
        const g = ctx.createRadialGradient(x, y, r * 0.4, x, y, glowR);
        g.addColorStop(0, col + '55');
        g.addColorStop(1, col + '00');
        ctx.fillStyle = g;
        ctx.beginPath(); ctx.arc(x, y, glowR, 0, Math.PI * 2); ctx.fill();
      }

      ctx.globalAlpha = dim ? 0.16 : 0.96;
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fillStyle = col;
      ctx.fill();

      if (!fastMode || inFocus) {
        ctx.lineWidth = 1.1 / view.k;
        ctx.strokeStyle = 'rgba(7, 9, 14, 0.75)';
        ctx.stroke();
      }

      if (n[2] === 'security' || n[2] === 'decision' || i === selected || i === hover) {
        ctx.beginPath();
        ctx.arc(x, y, r + 3.5 / view.k, 0, Math.PI * 2);
        ctx.strokeStyle = (i === selected || i === hover) ? '#f8fafc' : col;
        ctx.lineWidth = (i === selected ? 2 : 1.1) / view.k;
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
    }

    // Edge Relation Pills (Graphiti style)
    if (edgeLabels.length) {
      ctx.font = `600 ${9.5 / view.k}px ui-monospace, Menlo, Consolas, monospace`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      for (const [lx, ly, rel, col] of edgeLabels) {
        const tw = ctx.measureText(rel).width + 10 / view.k;
        const th = 15 / view.k;
        ctx.fillStyle = 'rgba(7, 9, 14, 0.88)';
        ctx.strokeStyle = col;
        ctx.lineWidth = 1 / view.k;
        ctx.beginPath();
        ctx.roundRect(lx - tw / 2, ly - th / 2, tw, th, 4 / view.k);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = '#e2e8f0';
        ctx.fillText(rel, lx, ly);
      }
      ctx.textAlign = 'start';
    }

    // Node Labels with collision avoidance
    const placed = [];
    const showAll = selected >= 0;
    const order = labelNodes.slice().sort((a, b) => deg[b] - deg[a]);
    ctx.font = `500 ${11 / view.k}px Inter, ui-sans-serif, system-ui, sans-serif`;
    ctx.textBaseline = 'middle';
    const maxLabels = view.k < 0.55 ? 18 : view.k < 0.8 ? 36 : view.k < 1.15 ? 76 : 420;
    let drawn = 0;
    for (const i of order) {
      if (selected >= 0 && i !== selected && !activeAdj.has(i)) continue;
      if (!showAll && drawn >= maxLabels) break;
      if (!showAll && i !== hover && deg[i] < 3 && view.k < 1.05) continue;
      const sx = pos[i * 2], sy = pos[i * 2 + 1];
      let label = (NODES[i][3] || NODES[i][4]).split('/').slice(-1)[0].split('::').slice(-1)[0];
      if (label.length > 28) label = label.slice(0, 26) + '…';
      const w = ctx.measureText(label).width;
      const box = [sx + 7, sy - 7, sx + 7 + w, sy + 7];
      let clash = false;
      for (const b of placed) if (!(box[2] < b[0] || box[0] > b[2] || box[3] < b[1] || box[1] > b[3])) { clash = true; break; }
      if (clash && i !== selected && i !== hover) continue;
      placed.push(box);
      drawn++;
      ctx.lineWidth = 3.2 / view.k;
      ctx.strokeStyle = 'rgba(7, 9, 14, 0.92)';
      ctx.strokeText(label, sx + 8, sy);
      ctx.fillStyle = (i === selected || i === hover) ? '#ffffff' : 'rgba(241, 245, 249, 0.84)';
      ctx.fillText(label, sx + 8, sy);
    }

    ctx.restore();
    document.getElementById('zoomv').textContent = view.k.toFixed(1) + 'x';
  }

  let rafId = 0;
  function scheduleDraw() {
    if (!rafId) rafId = requestAnimationFrame(loop);
  }
  function loop() {
    rafId = 0;
    const runningSim = simOn && !paused;
    if (runningSim) step();
    draw();
    if (runningSim || targetView || selected >= 0 || hover >= 0) {
      rafId = requestAnimationFrame(loop);
    }
  }

  // ---- Canvas Interaction ------------------------------------------------
  function zoomAt(mx, my, factor) {
    targetView = null;
    const [wx, wy] = toWorld(mx, my);
    view.k = Math.max(0.12, Math.min(6, view.k * factor));
    view.x = mx - wx * view.k; view.y = my - wy * view.k;
    userZoomed = true;
    scheduleDraw();
  }

  canvas.addEventListener('wheel', (e) => {
    e.preventDefault();
    const r = canvas.getBoundingClientRect();
    zoomAt(e.clientX - r.left, e.clientY - r.top, Math.exp(-e.deltaY * 0.0014));
  }, { passive: false });

  function pick(mx, my) {
    const [wx, wy] = toWorld(mx, my);
    let best = -1, bd = 1e9;
    const lim = (14 / view.k) ** 2;
    for (let i = 0; i < NODES.length; i++) {
      if (!visible[i]) continue;
      const dx = pos[i * 2] - wx, dy = pos[i * 2 + 1] - wy;
      const d = dx * dx + dy * dy;
      if (d < lim && d < bd) { bd = d; best = i; }
    }
    return best;
  }

  canvas.addEventListener('mousedown', (e) => {
    targetView = null;
    const r = canvas.getBoundingClientRect();
    const mx = e.clientX - r.left, my = e.clientY - r.top;
    lastMouse = { x: mx, y: my }; moved = false;
    const i = pick(mx, my);
    if (i >= 0) { dragging = i; alpha = Math.max(alpha, 0.35); if (!paused) simOn = true; }
    else panning = true;
  });
  canvas.addEventListener('mousemove', (e) => {
    const r = canvas.getBoundingClientRect();
    const mx = e.clientX - r.left, my = e.clientY - r.top;
    const prevHover = hover;
    hover = dragging >= 0 ? dragging : pick(mx, my);
    canvas.classList.toggle('pointer', hover >= 0 && !panning);
    if (dragging >= 0) {
      const [wx, wy] = toWorld(mx, my);
      pos[dragging * 2] = wx; pos[dragging * 2 + 1] = wy;
      vel[dragging * 2] = vel[dragging * 2 + 1] = 0; moved = true;
      scheduleDraw();
    } else if (panning) {
      view.x += mx - lastMouse.x; view.y += my - lastMouse.y;
      if (Math.hypot(mx - lastMouse.x, my - lastMouse.y) > 1) moved = true;
      canvas.classList.add('dragging');
      scheduleDraw();
    } else if (hover !== prevHover) {
      scheduleDraw();
    }
    lastMouse = { x: mx, y: my };
  });
  window.addEventListener('mouseup', () => {
    if (dragging >= 0 && !moved) select(dragging);
    else if (panning && !moved) select(-1);
    dragging = -1; panning = false; canvas.classList.remove('dragging');
  });
  canvas.addEventListener('dblclick', () => { userZoomed = false; fit(false, true); });

  // ---- Side Inspector ----------------------------------------------------
  const detail = document.getElementById('detail');
  const tabsEl = document.getElementById('side-tabs');
  function esc(s) { return String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }

  function renderSidebarHome() {
    tabsEl.style.display = 'flex';
    if (activeTab === 'layers') { renderLayersTab(); return; }
    let h = `<div class="empty">${esc(T('hint'))}</div>`;

    const guards = D.scans.filter(s => s.status === 'guard' && (project === 'ALL' || s.project === project));
    if (guards.length) {
      h += `<div class="sec-title"><span>${esc(T('guards_title'))}</span><span>${guards.length}</span></div>`;
      for (const s of guards.slice(0, 6)) {
        h += `<div class="guard-card">
          <div class="guard-head"><b>${esc(s.scan_id)} · ${esc(s.project)}</b><span class="sev-pill">${esc(s.severity)}</span></div>
          <div class="mono" style="color:#f1f5f9;margin-bottom:3px">${esc(s.symbol || s.rel_path)}</div>
          <div style="color:#cbd5e1">${esc(s.rule)}</div>
        </div>`;
      }
    }

    const evs = D.events.filter(ev => project === 'ALL' || ev.project === project);
    if (evs.length) {
      h += `<div class="sec-title"><span>${esc(T('timeline_title'))}</span><span>${evs.length}</span></div><div class="timeline">`;
      for (const ev of evs.slice(0, 20)) {
        const cls = ev.type === 'decision' ? 'tl-item decision' : ev.type === 'error' ? 'tl-item error' : 'tl-item';
        const tag = ev.type === 'decision' ? (lang === 'tr' ? 'KARAR' : 'DECISION') : ev.type.toUpperCase();
        h += `<div class="${cls}">
          <span class="tl-dot"></span>
          <div class="tl-top"><span class="tl-type">${esc(tag)}</span><span class="meta-tag">${esc(ev.project)}</span></div>
          <div class="tl-title">${esc(ev.title)}</div>` +
          (ev.summary ? `<div class="tl-sum">${esc(ev.summary)}</div>` : '') +
          `<div class="tl-meta">
            <span class="meta-tag">${esc(ev.agent)}</span>` +
            (ev.commit ? `<span class="meta-tag mono">${esc(ev.commit)}</span>` : '') +
            `<span class="meta-tag">${esc(ev.when)}</span>
          </div>
        </div>`;
      }
      h += `</div>`;
    }
    detail.innerHTML = h;
  }

  function renderLayersTab() {
    const kindCounts = {};
    for (let i = 0; i < NODES.length; i++) {
      if (project !== 'ALL' && NODES[i][1] !== project) continue;
      kindCounts[NODES[i][2]] = (kindCounts[NODES[i][2]] || 0) + 1;
    }
    const kindNames = T('kinds');
    let h = `<div class="sec-title"><span>${esc(T('kinds_title'))}</span></div><div class="legend-grid">`;
    for (const k of Object.keys(kindNames)) {
      const off = !!KIND_OFF[k];
      h += `<button class="leg-btn ${off ? 'off' : ''}" data-kind="${k}">
        <span class="leg-left"><i style="background:${COLORS[k]}"></i><span>${esc(kindNames[k])}</span></span>
        <span class="leg-cnt">${kindCounts[k] || 0}</span>
      </button>`;
    }
    h += `</div>`;

    const relCounts = {};
    let maxRel = 1;
    for (const [s, t, r] of EDGES) {
      if (!visible[s] || !visible[t]) continue;
      relCounts[r] = (relCounts[r] || 0) + 1;
      if (relCounts[r] > maxRel) maxRel = relCounts[r];
    }
    const rels = Object.entries(relCounts).sort((a, b) => b[1] - a[1]);
    h += `<div class="sec-title" style="margin-top:16px"><span>${esc(T('rels_title'))}</span><span>${rels.length}</span></div>`;
    for (const [r, cnt] of rels) {
      const pct = Math.max(4, Math.round((cnt / maxRel) * 100));
      h += `<div class="rel-row">
        <span class="rel-name">${esc(r)}</span>
        <div class="rel-bar-bg"><div class="rel-bar" style="width:${pct}%;background:${relColor(r)}"></div></div>
        <span class="rel-cnt">${cnt}</span>
      </div>`;
    }
    detail.innerHTML = h;
    detail.querySelectorAll('.leg-btn').forEach(b => {
      b.addEventListener('click', () => {
        const k = b.dataset.kind;
        KIND_OFF[k] = !KIND_OFF[k];
        rebuild(false);
        renderLayersTab();
      });
    });
  }

  function select(i) {
    selected = i;
    scheduleDraw();
    if (i < 0) {
      renderSidebarHome();
      return;
    }
    tabsEl.style.display = 'none';
    const n = NODES[i];
    const color = kindColor(n[2]);
    const slice = n[4] ? (n[5] ? `${n[4]}:L${n[5]}-L${n[6]}` : n[4]) : '';
    const guards = D.scans.filter(s => s.project === n[1] && (n[4] && s.rel_path && n[4].endsWith(s.rel_path)) && (!s.symbol || (n[3] || '').endsWith(s.symbol)));

    const incoming = [], outgoing = [];
    for (const [j, rel, dir] of adj[i]) {
      if (dir === -1) incoming.push([j, rel]);
      else outgoing.push([j, rel]);
    }
    incoming.sort((a, b) => deg[b[0]] - deg[a[0]]);
    outgoing.sort((a, b) => deg[b[0]] - deg[a[0]]);

    let h = `<button class="back-btn" id="back-home">${esc(T('back'))}</button>`;
    h += `<div class="sec-title"><span>${esc(T('proj_kind'))}</span></div>
          <div><span class="chip">${esc(n[1])}</span><span class="chip" style="border-color:${color};color:${color}">${esc(n[2])}</span></div>`;
    h += `<div class="sec-title"><span>${esc(T('name'))}</span></div><div class="node-title mono">${esc(n[3] || n[4])}</div>`;

    if (slice) {
      h += `<div class="sec-title"><span>${esc(T('slice'))}</span></div>
            <div class="slice-box"><span class="mono">${esc(slice)}</span><button class="copy-btn" id="copy-slice">${esc(T('copy'))}</button></div>`;
    }
    if (n[7]) {
      h += `<div class="sec-title"><span>${esc(T('sig'))}</span></div><div class="sig-box mono">${esc(n[7])}</div>`;
    }
    h += `<div class="sec-title"><span>${esc(T('blast'))}</span><span>${deg[i]} ${esc(T('edges_word'))}</span></div>`;

    for (const s of guards) {
      h += `<div class="guard-card"><div class="guard-head"><b>${esc(s.scan_id)}</b><span class="sev-pill">${esc(s.severity)} / ${esc(s.status)}</span></div>${esc(s.rule)}</div>`;
    }

    const renderGroup = (title, list) => {
      if (!list.length) return '';
      let out = `<div class="sec-title"><span>${esc(title)}</span><span>${list.length}</span></div>`;
      for (const [j, rel] of list.slice(0, 16)) {
        const lbl = (NODES[j][3] || NODES[j][4]).split('::').slice(-1)[0];
        out += `<button class="nbr" data-j="${j}">
          <span class="nbr-left"><span style="color:${kindColor(NODES[j][2])}">●</span><span class="nbr-name">${esc(lbl)}</span></span>
          <span class="nbr-rel">${esc(rel)}</span>
        </button>`;
      }
      return out;
    };
    h += renderGroup(T('incoming'), incoming);
    h += renderGroup(T('outgoing'), outgoing);

    detail.innerHTML = h;
    document.getElementById('back-home').addEventListener('click', () => select(-1));
    const cpBtn = document.getElementById('copy-slice');
    if (cpBtn && navigator.clipboard) {
      cpBtn.addEventListener('click', () => {
        navigator.clipboard.writeText(slice).then(() => {
          cpBtn.textContent = T('copied');
          setTimeout(() => { cpBtn.textContent = T('copy'); }, 1400);
        }).catch(() => {});
      });
    }
    detail.querySelectorAll('.nbr').forEach(b => b.addEventListener('click', () => focusNode(+b.dataset.j)));
  }

  function focusNode(j) {
    if (!visible[j]) {
      const n = NODES[j];
      LAYER_ON[KIND_GROUP[n[2]] || 'code'] = true;
      KIND_OFF[n[2]] = false;
      if (project !== 'ALL' && n[1] !== project) { project = n[1]; document.getElementById('project').value = n[1]; }
      else if (isCompactActive()) { compactMode = false; }
      syncLayerButtons(); rebuild(false);
    }
    select(j);
    const kTarget = Math.max(view.k, 1.15);
    targetView = {
      x: W / 2 - pos[j * 2] * kTarget,
      y: H / 2 - pos[j * 2 + 1] * kTarget,
      k: kTarget
    };
    userZoomed = true;
    scheduleDraw();
  }

  // ---- Controls & Live Search Palette ------------------------------------
  const psel = document.getElementById('project');
  function populateProjects() {
    const cur = psel.value;
    psel.innerHTML = `<option value="ALL">${esc(T('all_projects'))}</option>` +
      D.projects.map(p => `<option value="${esc(p)}">${esc(p)}</option>`).join('');
    if (cur && (cur === 'ALL' || D.projects.includes(cur))) psel.value = cur;
    else psel.value = D.projects.includes('corememory') ? 'corememory' : (D.projects[0] || 'ALL');
  }
  populateProjects();
  project = psel.value;
  psel.addEventListener('change', () => {
    project = psel.value; select(-1); rebuild(true);
    view = { x: 0, y: 0, k: 1 }; userZoomed = false; fit(false, true); scheduleDraw();
  });

  document.getElementById('compact').addEventListener('click', () => {
    compactMode = !compactMode;
    select(-1); rebuild(true);
    userZoomed = false; fit(false, true); scheduleDraw();
  });

  document.querySelectorAll('button[data-layer]').forEach(b => {
    b.addEventListener('click', () => {
      LAYER_ON[b.dataset.layer] = !LAYER_ON[b.dataset.layer];
      b.classList.toggle('on', LAYER_ON[b.dataset.layer]);
      rebuild(false);
    });
  });
  function syncLayerButtons() {
    document.querySelectorAll('button[data-layer]').forEach(b =>
      b.classList.toggle('on', !!LAYER_ON[b.dataset.layer]));
  }

  document.getElementById('z-in').addEventListener('click', () => zoomAt(W / 2, H / 2, 1.28));
  document.getElementById('z-out').addEventListener('click', () => zoomAt(W / 2, H / 2, 0.78));
  document.getElementById('fit').addEventListener('click', () => { userZoomed = false; fit(false, true); scheduleDraw(); });
  document.getElementById('relayout').addEventListener('click', () => { paused = false; updatePauseBtn(); rebuild(true); });
  const freezeBtn = document.getElementById('freeze');
  function updatePauseBtn() {
    freezeBtn.textContent = paused ? T('resume') : T('pause');
    freezeBtn.classList.toggle('on', paused);
  }
  freezeBtn.addEventListener('click', () => { paused = !paused; if (!paused) simOn = true; updatePauseBtn(); scheduleDraw(); });

  tabsEl.querySelectorAll('.tab').forEach(t => {
    t.addEventListener('click', () => {
      activeTab = t.dataset.tab;
      tabsEl.querySelectorAll('.tab').forEach(x => x.classList.toggle('active', x === t));
      renderSidebarHome();
    });
  });

  // Live search dropdown
  const search = document.getElementById('search');
  const sDrop = document.getElementById('search-drop');
  function runSearchDropdown() {
    const q = search.value.trim().toLowerCase();
    if (!q) { sDrop.classList.remove('open'); sDrop.innerHTML = ''; return; }
    const hits = [];
    for (let i = 0; i < NODES.length; i++) {
      if (project !== 'ALL' && NODES[i][1] !== project) continue;
      const n = NODES[i];
      if ((n[3] || '').toLowerCase().includes(q) || (n[4] || '').toLowerCase().includes(q)) {
        hits.push(i);
        if (hits.length >= 12) break;
      }
    }
    if (!hits.length) {
      sDrop.innerHTML = `<div style="padding:8px 10px;font-size:11.5px;color:#64748b">No matches</div>`;
      sDrop.classList.add('open');
      return;
    }
    sDrop.innerHTML = hits.map(i => {
      const n = NODES[i];
      const name = (n[3] || n[4]).split('::').slice(-1)[0];
      return `<button class="s-item" data-i="${i}">
        <span class="s-dot" style="background:${kindColor(n[2])}"></span>
        <span class="s-main">
          <div class="s-name">${esc(name)}</div>
          <div class="s-sub mono">${esc(n[1])} · ${esc(n[4] || n[3])}</div>
        </span>
        <span class="s-badge">${esc(n[2])}</span>
      </button>`;
    }).join('');
    sDrop.classList.add('open');
    sDrop.querySelectorAll('.s-item').forEach(b => {
      b.addEventListener('click', () => {
        sDrop.classList.remove('open');
        focusNode(+b.dataset.i);
      });
    });
  }
  search.addEventListener('input', runSearchDropdown);
  search.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { sDrop.classList.remove('open'); search.blur(); return; }
    if (e.key === 'Enter') {
      const first = sDrop.querySelector('.s-item');
      if (first) { sDrop.classList.remove('open'); focusNode(+first.dataset.i); }
    }
  });
  document.addEventListener('click', (e) => {
    if (!e.target.closest('.search-wrap')) sDrop.classList.remove('open');
  });
  document.addEventListener('keydown', (e) => {
    if ((e.key === '/' || (e.ctrlKey && e.key.toLowerCase() === 'k')) && document.activeElement !== search) {
      e.preventDefault(); search.focus(); search.select();
    }
  });

  // Bilingual TR/EN switch
  function applyLang() {
    document.querySelectorAll('[data-i18n]').forEach(el => {
      el.textContent = T(el.dataset.i18n);
    });
    search.placeholder = T('search_ph');
    document.getElementById('lang-btn').textContent = lang.toUpperCase();
    document.getElementById('gen').textContent = T('updated') + ' ' + D.generated_at;
    populateProjects();
    updateCounts();
    updatePauseBtn();
    if (selected >= 0) select(selected);
    else renderSidebarHome();
  }
  document.getElementById('lang-btn').addEventListener('click', () => {
    lang = lang === 'tr' ? 'en' : 'tr';
    applyLang();
  });

  document.getElementById('gen').textContent = T('updated') + ' ' + D.generated_at;
  resize();
  rebuild(true);
  renderSidebarHome();
  loop();
  setTimeout(() => { userZoomed = false; fit(false, true); scheduleDraw(); }, 1100);
})();
</script>
</body>
</html>
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/corememory.db")
    ap.add_argument("--out", default="data/brain/index.html")
    args = ap.parse_args()

    db = Path(args.db)
    out = Path(args.out)
    payload = build_payload(db)
    out.parent.mkdir(parents=True, exist_ok=True)
    html = HTML_TEMPLATE.replace("__DATA__", json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    out.write_text(html, encoding="utf-8")
    print(json.dumps({
        "status": "written",
        "out": str(out),
        "bytes": out.stat().st_size,
        "nodes": len(payload["nodes"]),
        "edges": len(payload["edges"]),
        "projects": len(payload["projects"]),
        "scans": len(payload["scans"]),
        "events": len(payload["events"]),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
