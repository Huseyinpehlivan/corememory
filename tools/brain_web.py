#!/usr/bin/env python3
"""CoreMemory Brain Web — password-protected static graph site generator.

Reads the hub SQLite database (read-only) and writes a single self-contained
HTML file (zero CDN, zero external JS) that renders the 3-pillar graph:
code skeleton, handoff/decision memory, and security guardrails.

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
    "symbol": "#5f818f",
    "file": "#7d8bd0",
    "doc": "#8d8f9a",
    "table": "#c98d3a",
    "endpoint": "#d9a45b",
    "handoff": "#5fbf82",
    "decision": "#45c4b0",
    "security": "#e0645d",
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
            "ORDER BY created_at DESC LIMIT 60"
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
    --ink:#0b0c0e; --surface:#15181d; --surface2:#1c2027; --line:#262b34;
    --paper:#f2ede4; --muted:#8b929e; --amber:#c98d3a; --steel:#5f818f;
    --ok:#5fbf82; --teal:#45c4b0; --danger:#e0645d;
  }
  * { box-sizing: border-box; }
  html, body { margin:0; height:100%; background:var(--ink); color:var(--paper);
    font-family: ui-sans-serif, system-ui, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
  #app { display:flex; height:100%; }
  #stage { position:relative; flex:1; min-width:0; }
  canvas { display:block; width:100%; height:100%; cursor:grab; }
  canvas.dragging { cursor:grabbing; }

  header { position:absolute; top:0; left:0; right:0; padding:14px 18px;
    display:flex; gap:10px; align-items:center; flex-wrap:wrap;
    background:linear-gradient(180deg, rgba(11,12,14,.96), rgba(11,12,14,.55) 70%, transparent);
    z-index:5; pointer-events:none; }
  header > * { pointer-events:auto; }
  .brand { font-weight:700; letter-spacing:.14em; text-transform:uppercase; font-size:12px; color:var(--amber); }
  .brand small { display:block; letter-spacing:.02em; text-transform:none; font-weight:400;
    color:var(--muted); font-size:11px; margin-top:2px; }
  select, input[type=search], button {
    background:var(--surface); color:var(--paper); border:1px solid var(--line);
    border-radius:8px; padding:7px 10px; font-size:12.5px; outline:none; }
  input[type=search] { width:190px; }
  select:focus, input[type=search]:focus { border-color:var(--amber); }
  button { cursor:pointer; }
  button:hover { border-color:#3a4250; }
  button.on { border-color:var(--amber); color:var(--amber); }
  .spacer { flex:1; }

  #hud { position:absolute; left:18px; bottom:14px; display:flex; gap:14px; flex-wrap:wrap;
    font-size:11.5px; color:var(--muted); z-index:5;
    background:rgba(21,24,29,.78); padding:7px 12px; border:1px solid var(--line); border-radius:8px; }
  #hud b { color:var(--paper); font-weight:600; }

  aside { width:340px; flex:0 0 340px; background:var(--surface); border-left:1px solid var(--line);
    display:flex; flex-direction:column; overflow:hidden; }
  .panel { padding:15px 18px; border-bottom:1px solid var(--line); }
  .panel h3 { margin:0 0 8px; font-size:11px; letter-spacing:.14em; text-transform:uppercase;
    color:var(--muted); font-weight:600; }
  .stat { display:flex; gap:16px; font-size:12px; color:var(--muted); }
  .stat b { color:var(--paper); font-size:15px; display:block; font-weight:600; }
  #detail { flex:1; overflow:auto; padding:16px 18px; }
  .k { font-size:10.5px; letter-spacing:.1em; text-transform:uppercase; color:var(--muted); margin-top:12px; }
  .v { font-size:12.5px; word-break:break-word; margin-top:3px; line-height:1.45; }
  code, .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size:11.5px; }
  .chip { display:inline-block; padding:2px 8px; border-radius:99px; font-size:11px;
    border:1px solid var(--line); color:var(--muted); margin:0 4px 4px 0; }
  .nbr { display:block; width:100%; text-align:left; background:var(--surface2); border:1px solid var(--line);
    color:var(--paper); border-radius:6px; padding:6px 8px; margin-bottom:5px; font-size:11.5px;
    overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .nbr:hover { border-color:var(--amber); }
  .guard { background:rgba(224,100,93,.1); border:1px solid rgba(224,100,93,.35);
    border-radius:8px; padding:8px 10px; margin-top:8px; font-size:11.5px; }
  .guard b { color:var(--danger); }
  .ev { border-left:2px solid var(--ok); padding:3px 0 3px 10px; margin-bottom:10px; font-size:11.5px; line-height:1.45; }
  .ev.decision { border-left-color:var(--teal); }
  .ev small { color:var(--muted); display:block; margin-top:2px; }
  .legend { display:grid; grid-template-columns:1fr 1fr; gap:6px 10px; font-size:11.5px; color:var(--muted); }
  .legend i { display:inline-block; width:9px; height:9px; border-radius:50%; margin-right:6px; }
  .empty { color:var(--muted); font-size:12px; line-height:1.55; margin-bottom:12px; }
  @media (max-width: 820px) {
    #app { flex-direction:column; }
    aside { width:100%; flex:0 0 44%; border-left:none; border-top:1px solid var(--line); }
  }
</style>
</head>
<body>
<div id="app">
  <div id="stage">
    <canvas id="c"></canvas>
    <header>
      <div class="brand">CoreMemory<small>Yazılım Beyni Grafı · Pehlivan Core</small></div>
      <select id="project"></select>
      <input id="search" type="search" placeholder="Sembol, dosya, karar ara...">
      <button class="on" data-layer="code">Kod Grafı</button>
      <button class="on" data-layer="memory">Hafıza</button>
      <button class="on" data-layer="security">Kalkan</button>
      <button id="compact" class="on" title="Tüm projeler modunda yaprak sembolleri sadeleştirir" style="display:none">Özet Mod</button>
      <div class="spacer"></div>
      <button id="fit">Sığdır</button>
    </header>
    <div id="hud">
      <span>düğüm <b id="ncount">0</b></span>
      <span>bağlantı <b id="ecount">0</b></span>
      <span>ölçek <b id="zoomv">1.0x</b></span>
      <span id="commit-hud"></span>
      <span id="gen"></span>
    </div>
  </div>

  <aside>
    <div class="panel">
      <h3>Graf Özeti</h3>
      <div class="stat">
        <div><b id="s-nodes">0</b>düğüm</div>
        <div><b id="s-edges">0</b>bağlantı</div>
        <div><b id="s-decisions">0</b>karar</div>
        <div><b id="s-guards">0</b>kalkan</div>
      </div>
    </div>
    <div class="panel">
      <h3>Katman Renkleri</h3>
      <div class="legend" id="legend"></div>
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
  const KIND_GROUP = { symbol:'code', file:'code', doc:'code', table:'code', endpoint:'code',
                       handoff:'memory', decision:'memory', security:'security' };
  const LAYER_ON = { code:true, memory:true, security:true };
  let compactAll = true;

  // Per-project constellation centers when viewing ALL projects
  const PROJ_ANCHOR = {};
  D.projects.forEach((p, idx) => {
    const ang = (idx / Math.max(1, D.projects.length)) * Math.PI * 2;
    const rad = D.projects.length > 1 ? 420 : 0;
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
  window.addEventListener('resize', resize);

  // ---- state -------------------------------------------------------------
  let adj = NODES.map(() => []);
  EDGES.forEach(([s, t, r]) => { adj[s].push([t, r, 1]); adj[t].push([s, r, -1]); });
  const deg = NODES.map((_, i) => adj[i].length);

  let project = 'ALL';
  let visible = new Uint8Array(NODES.length);
  let pos = new Float32Array(NODES.length * 2);
  let vel = new Float32Array(NODES.length * 2);
  let alpha = 1, simOn = true;
  let view = { x: 0, y: 0, k: 1 };
  let selected = -1, hover = -1, dragging = -1, panning = false, moved = false;
  let lastMouse = { x: 0, y: 0 };
  let labelNodes = [];

  function kindColor(k) { return COLORS[k] || '#5f818f'; }
  function passesFilter(i) {
    const n = NODES[i];
    if (project !== 'ALL' && n[1] !== project) return false;
    const grp = KIND_GROUP[n[2]] || 'code';
    if (!LAYER_ON[grp]) return false;
    if (project === 'ALL' && compactAll) {
      // Keep memory/security/endpoints/tables/files and high-connectivity hub symbols (>=4 edges)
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
      if (reseed || (!pos[i*2] && !pos[i*2+1])) {
        const anchor = project === 'ALL' ? (PROJ_ANCHOR[NODES[i][1]] || [0, 0]) : [0, 0];
        const a = m * 2.399963, r = 18 * Math.sqrt((m % 90) + 1);
        pos[i*2] = anchor[0] + Math.cos(a) * r;
        pos[i*2+1] = anchor[1] + Math.sin(a) * r;
        vel[i*2] = 0; vel[i*2+1] = 0;
      }
      m++;
    }
    alpha = 1; simOn = true;
    updateCounts();
  }
  function updateCounts() {
    let n = 0; for (let i = 0; i < NODES.length; i++) n += visible[i];
    let e = 0;
    for (const [s, t] of EDGES) if (visible[s] && visible[t]) e++;
    document.getElementById('ncount').textContent = project === 'ALL' && compactAll ? `${n} / ${NODES.length}` : n;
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
    cBtn.style.display = project === 'ALL' ? '' : 'none';
    cBtn.classList.toggle('on', compactAll);
    cBtn.textContent = compactAll ? 'Özet Mod' : 'Tüm Düğümler';
  }

  // ---- force simulation (grid-based repulsion + spring edges) ------------
  const CELL = 120;
  function step() {
    if (!simOn) return;
    const ids = [];
    for (let i = 0; i < NODES.length; i++) if (visible[i]) ids.push(i);
    const grid = new Map();
    for (const i of ids) {
      const cx = Math.floor(pos[i*2] / CELL), cy = Math.floor(pos[i*2+1] / CELL);
      const key = cx + ':' + cy;
      let arr = grid.get(key); if (!arr) { arr = []; grid.set(key, arr); }
      arr.push(i);
    }
    const nVis = Math.max(1, ids.length);
    const rep = (700 + 760 * Math.sqrt(nVis)) * alpha;
    const idealLen = 60 + Math.sqrt(nVis) * 8;
    for (const i of ids) {
      const cx = Math.floor(pos[i*2] / CELL), cy = Math.floor(pos[i*2+1] / CELL);
      for (let gx = cx - 1; gx <= cx + 1; gx++) {
        for (let gy = cy - 1; gy <= cy + 1; gy++) {
          const arr = grid.get(gx + ':' + gy); if (!arr) continue;
          for (const j of arr) {
            if (j === i) continue;
            let dx = pos[i*2] - pos[j*2], dy = pos[i*2+1] - pos[j*2+1];
            let d2 = dx*dx + dy*dy;
            if (d2 < 0.01) { dx = Math.random() - .5; dy = Math.random() - .5; d2 = .25; }
            if (d2 > CELL*CELL*4) continue;
            const f = rep / d2;
            vel[i*2] += dx * f * 0.0012; vel[i*2+1] += dy * f * 0.0012;
          }
        }
      }
      const anchor = project === 'ALL' ? (PROJ_ANCHOR[NODES[i][1]] || [0, 0]) : [0, 0];
      const grav = project === 'ALL' ? 0.0018 : 0.00024;
      vel[i*2] -= (pos[i*2] - anchor[0]) * grav * alpha;
      vel[i*2+1] -= (pos[i*2+1] - anchor[1]) * grav * alpha;
    }
    const k = 0.012 * alpha;
    for (const [s, t] of EDGES) {
      if (!visible[s] || !visible[t]) continue;
      const dx = pos[t*2] - pos[s*2], dy = pos[t*2+1] - pos[s*2+1];
      const d = Math.sqrt(dx*dx + dy*dy) || 0.01;
      const f = (d - idealLen) * k;
      vel[s*2] += dx / d * f; vel[s*2+1] += dy / d * f;
      vel[t*2] -= dx / d * f; vel[t*2+1] -= dy / d * f;
    }
    const minD = 17;
    for (const i of ids) {
      const cx = Math.floor(pos[i*2] / CELL), cy = Math.floor(pos[i*2+1] / CELL);
      for (let gx = cx - 1; gx <= cx + 1; gx++) {
        for (let gy = cy - 1; gy <= cy + 1; gy++) {
          const arr = grid.get(gx + ':' + gy); if (!arr) continue;
          for (const j of arr) {
            if (j <= i) continue;
            let dx = pos[j*2] - pos[i*2], dy = pos[j*2+1] - pos[i*2+1];
            let d = Math.sqrt(dx*dx + dy*dy) || 0.01;
            if (d < minD) {
              const push = (minD - d) * 0.5;
              const ux = dx / d, uy = dy / d;
              if (i !== dragging) { pos[i*2] -= ux * push; pos[i*2+1] -= uy * push; }
              if (j !== dragging) { pos[j*2] += ux * push; pos[j*2+1] += uy * push; }
            }
          }
        }
      }
    }
    for (const i of ids) {
      if (i === dragging) { vel[i*2] *= .5; vel[i*2+1] *= .5; continue; }
      vel[i*2] *= 0.86; vel[i*2+1] *= 0.86;
      pos[i*2] += vel[i*2]; pos[i*2+1] += vel[i*2+1];
    }
    alpha *= 0.992;
    if (alpha < 0.02) { simOn = false; if (!view.k) fit(); else if (view.k === 1) fit(); }
    if (alpha < 0.6 && !userZoomed) fit(true);
  }
  let userZoomed = false;

  function fit(soft) {
    const xs = [], ys = [];
    for (let i = 0; i < NODES.length; i++) {
      if (!visible[i]) continue;
      xs.push(pos[i*2]); ys.push(pos[i*2+1]);
    }
    if (!xs.length) return;
    xs.sort((a, b) => a - b); ys.sort((a, b) => a - b);
    const q = (arr, f) => arr[Math.min(arr.length - 1, Math.max(0, Math.floor(f * (arr.length - 1))))];
    const minx = xs.length > 40 ? q(xs, 0.02) : xs[0];
    const maxx = xs.length > 40 ? q(xs, 0.98) : xs[xs.length - 1];
    const miny = ys.length > 40 ? q(ys, 0.02) : ys[0];
    const maxy = ys.length > 40 ? q(ys, 0.98) : ys[ys.length - 1];
    const pad = 60;
    const k = Math.min((W - pad*2) / Math.max(1, maxx - minx), (H - pad*2) / Math.max(1, maxy - miny));
    view.k = Math.max(0.15, Math.min(k, 2.2));
    view.x = W/2 - ((minx + maxx)/2) * view.k;
    view.y = H/2 - ((miny + maxy)/2) * view.k;
    if (!soft) userZoomed = false;
  }

  function toWorld(sx, sy) { return [(sx - view.x) / view.k, (sy - view.y) / view.k]; }
  function toScreen(wx, wy) { return [wx * view.k + view.x, wy * view.k + view.y]; }

  // ---- drawing ----------------------------------------------------------
  function draw() {
    ctx.clearRect(0, 0, W, H);
    ctx.save();
    ctx.translate(view.x, view.y); ctx.scale(view.k, view.k);

    if (project === 'ALL' && selected < 0) {
      ctx.font = `600 ${12 / view.k}px ui-sans-serif, system-ui, sans-serif`;
      ctx.textAlign = 'center';
      for (const p of D.projects) {
        const a = PROJ_ANCHOR[p];
        if (!a) continue;
        ctx.fillStyle = 'rgba(201,141,58,.34)';
        ctx.fillText(p.toUpperCase(), a[0], a[1] - 115);
      }
      ctx.textAlign = 'start';
    }

    const selAdj = new Set();
    if (selected >= 0) { for (const [j] of adj[selected]) selAdj.add(j); }
    ctx.lineWidth = 1 / view.k;
    for (const [s, t] of EDGES) {
      if (!visible[s] || !visible[t]) continue;
      const isSel = (selected >= 0 && (s === selected || t === selected));
      if (selected >= 0 && !isSel) continue;
      ctx.strokeStyle = isSel ? 'rgba(201,141,58,.55)' : 'rgba(95,129,143,.16)';
      ctx.beginPath();
      ctx.moveTo(pos[s*2], pos[s*2+1]);
      ctx.lineTo(pos[t*2], pos[t*2+1]);
      ctx.stroke();
    }

    for (let i = 0; i < NODES.length; i++) {
      if (!visible[i]) continue;
      if (selected >= 0 && i !== selected && !selAdj.has(i)) continue;
      const n = NODES[i];
      const r = Math.min(9, 2.6 + Math.sqrt(deg[i]) * 0.95);
      ctx.beginPath();
      ctx.arc(pos[i*2], pos[i*2+1], r, 0, Math.PI * 2);
      ctx.fillStyle = kindColor(n[2]);
      ctx.globalAlpha = (i === selected) ? 1 : 0.92;
      ctx.fill();
      ctx.globalAlpha = 1;
      if (i === selected || i === hover) {
        ctx.beginPath();
        ctx.arc(pos[i*2], pos[i*2+1], r + 4 / view.k, 0, Math.PI * 2);
        ctx.strokeStyle = '#c98d3a'; ctx.lineWidth = 1.4 / view.k; ctx.stroke();
      }
    }

    const placed = [];
    const showAll = selected >= 0;
    const order = labelNodes.slice().sort((a, b) => deg[b] - deg[a]);
    ctx.font = `${11 / view.k}px ui-monospace, Menlo, Consolas, monospace`;
    ctx.textBaseline = 'middle';
    const maxLabels = view.k < 0.55 ? 18 : view.k < 0.8 ? 34 : view.k < 1.1 ? 72 : 400;
    let drawn = 0;
    for (const i of order) {
      if (selected >= 0 && i !== selected && !selAdj.has(i)) continue;
      if (!showAll && drawn >= maxLabels) break;
      if (!showAll && i !== hover && deg[i] < 3 && view.k < 1.05) continue;
      const [sx, sy] = [pos[i*2], pos[i*2+1]];
      let label = (NODES[i][3] || NODES[i][4]).split('/').slice(-1)[0].split('::').slice(-1)[0];
      if (label.length > 26) label = label.slice(0, 24) + '…';
      const w = ctx.measureText(label).width;
      const box = [sx + 6, sy - 7, sx + 6 + w, sy + 7];
      let clash = false;
      for (const b of placed) if (!(box[2] < b[0] || box[0] > b[2] || box[3] < b[1] || box[1] > b[3])) { clash = true; break; }
      if (clash && i !== selected && i !== hover) continue;
      placed.push(box);
      drawn++;
      ctx.lineWidth = 3 / view.k;
      ctx.strokeStyle = 'rgba(11,12,14,.85)';
      ctx.strokeText(label, sx + 7, sy);
      ctx.fillStyle = i === selected ? '#f2ede4' : 'rgba(242,237,228,.78)';
      ctx.fillText(label, sx + 7, sy);
    }
    ctx.restore();
    document.getElementById('zoomv').textContent = view.k.toFixed(1) + 'x';
  }

  function loop() { step(); draw(); requestAnimationFrame(loop); }

  // ---- interaction ------------------------------------------------------
  canvas.addEventListener('wheel', (e) => {
    e.preventDefault();
    const r = canvas.getBoundingClientRect();
    const mx = e.clientX - r.left, my = e.clientY - r.top;
    const [wx, wy] = toWorld(mx, my);
    const f = Math.exp(-e.deltaY * 0.0014);
    view.k = Math.max(0.12, Math.min(6, view.k * f));
    view.x = mx - wx * view.k; view.y = my - wy * view.k;
    userZoomed = true;
  }, { passive: false });

  function pick(mx, my) {
    const [wx, wy] = toWorld(mx, my);
    let best = -1, bd = 1e9;
    const lim = (12 / view.k) ** 2;
    for (let i = 0; i < NODES.length; i++) {
      if (!visible[i]) continue;
      const dx = pos[i*2] - wx, dy = pos[i*2+1] - wy;
      const d = dx*dx + dy*dy;
      if (d < lim && d < bd) { bd = d; best = i; }
    }
    return best;
  }

  canvas.addEventListener('mousedown', (e) => {
    const r = canvas.getBoundingClientRect();
    const mx = e.clientX - r.left, my = e.clientY - r.top;
    lastMouse = { x: mx, y: my }; moved = false;
    const i = pick(mx, my);
    if (i >= 0) { dragging = i; alpha = Math.max(alpha, .35); simOn = true; }
    else panning = true;
  });
  canvas.addEventListener('mousemove', (e) => {
    const r = canvas.getBoundingClientRect();
    const mx = e.clientX - r.left, my = e.clientY - r.top;
    hover = dragging >= 0 ? dragging : pick(mx, my);
    if (dragging >= 0) {
      const [wx, wy] = toWorld(mx, my);
      pos[dragging*2] = wx; pos[dragging*2+1] = wy;
      vel[dragging*2] = vel[dragging*2+1] = 0; moved = true;
    } else if (panning) {
      view.x += mx - lastMouse.x; view.y += my - lastMouse.y;
      canvas.classList.add('dragging');
    }
    lastMouse = { x: mx, y: my };
  });
  window.addEventListener('mouseup', () => {
    if (dragging >= 0 && !moved) select(dragging);
    else if (panning && !moved) select(-1);
    dragging = -1; panning = false; canvas.classList.remove('dragging');
  });
  canvas.addEventListener('dblclick', () => { userZoomed = false; fit(); });

  // ---- side panel -------------------------------------------------------
  const detail = document.getElementById('detail');
  function esc(s) { return String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
  function renderOverview() {
    let h = '<div class="empty">Bir düğüme tıklayın: satır aralığı, imza, çağıran/çağrılan ilişkiler ve bağlı güvenlik kurallarını görürsünüz.</div>';
    const guards = D.scans.filter(s => s.status === 'guard' && (project === 'ALL' || s.project === project));
    if (guards.length) {
      h += `<div class="k">Aktif Güvenlik Kalkanları (${guards.length})</div>`;
      for (const s of guards.slice(0, 6)) {
        h += `<div class="guard"><b>${esc(s.scan_id)} · ${esc(s.project)}</b><br><span class="mono">${esc(s.symbol || s.rel_path)}</span> — ${esc(s.rule)}</div>`;
      }
    }
    const evs = D.events.filter(ev => project === 'ALL' || ev.project === project);
    if (evs.length) {
      h += `<div class="k">Mimari Kararlar & Son Devirler (${evs.length})</div><div style="margin-top:8px">`;
      for (const ev of evs.slice(0, 14)) {
        const cls = ev.type === 'decision' ? 'ev decision' : 'ev';
        const tag = ev.type === 'decision' ? 'KARAR' : ev.type.toUpperCase();
        h += `<div class="${cls}"><b>${esc(tag)} · ${esc(ev.title)}</b>` +
             (ev.summary ? `<div>${esc(ev.summary)}</div>` : '') +
             `<small>${esc(ev.project)} · ${esc(ev.agent)}${ev.commit ? ' · ' + esc(ev.commit) : ''} · ${esc(ev.when)}</small></div>`;
      }
      h += '</div>';
    }
    detail.innerHTML = h;
  }

  function select(i) {
    selected = i;
    if (i < 0) {
      renderOverview();
      return;
    }
    const n = NODES[i];
    const color = kindColor(n[2]);
    const nbrs = adj[i].slice().sort((a, b) => deg[b[0]] - deg[a[0]]).slice(0, 40);
    const slice = n[4] ? `${n[4]}:L${n[5]}-L${n[6]}` : '';
    const guards = D.scans.filter(s => s.project === n[1] && (n[4] && s.rel_path && n[4].endsWith(s.rel_path)) && (!s.symbol || (n[3] || '').endsWith(s.symbol)));
    let h = `<div class="k">Proje & Tür</div><div class="v"><span class="chip">${esc(n[1])}</span><span class="chip" style="border-color:${color};color:${color}">${esc(n[2])}</span></div>`;
    h += `<div class="k">Ad</div><div class="v mono">${esc(n[3] || n[4])}</div>`;
    if (slice) h += `<div class="k">Konum</div><div class="v mono">${esc(slice)}</div>`;
    if (n[7]) h += `<div class="k">İmza</div><div class="v mono">${esc(n[7])}</div>`;
    h += `<div class="k">Bağlantı</div><div class="v">${deg[i]} kenar</div>`;
    for (const s of guards) {
      h += `<div class="guard"><b>${esc(s.scan_id)} · ${esc(s.severity)} / ${esc(s.status)}</b><br>${esc(s.rule)}</div>`;
    }
    if (nbrs.length) {
      h += `<div class="k">Komşular (${nbrs.length})</div>`;
      for (const [j, rel] of nbrs.slice(0, 14)) {
        h += `<button class="nbr" data-j="${j}"><span style="color:${kindColor(NODES[j][2])}">●</span>
              ${esc((NODES[j][3] || NODES[j][4]).split('::').slice(-1)[0])}
              <span style="color:#8b929e"> · ${esc(rel)}</span></button>`;
      }
    }
    detail.innerHTML = h;
    detail.querySelectorAll('.nbr').forEach(b => b.addEventListener('click', () => focusNode(+b.dataset.j)));
  }
  function focusNode(j) {
    if (!visible[j]) {
      const n = NODES[j];
      LAYER_ON[KIND_GROUP[n[2]] || 'code'] = true;
      if (project !== 'ALL' && n[1] !== project) { project = n[1]; document.getElementById('project').value = n[1]; }
      else if (project === 'ALL' && compactAll) { compactAll = false; }
      syncLayerButtons(); rebuild(false);
    }
    select(j);
    const [sx, sy] = toScreen(pos[j*2], pos[j*2+1]);
    view.x += W/2 - sx; view.y += H/2 - sy;
    alpha = Math.max(alpha, .4); simOn = true; userZoomed = true;
  }

  // ---- controls ---------------------------------------------------------
  const psel = document.getElementById('project');
  psel.innerHTML = '<option value="ALL">Tüm projeler</option>' +
    D.projects.map(p => `<option value="${esc(p)}">${esc(p)}</option>`).join('');
  const preferred = D.projects.includes('corememory') ? 'corememory' : D.projects[0];
  psel.value = preferred || 'ALL';
  project = psel.value;
  psel.addEventListener('change', () => {
    project = psel.value; select(-1); rebuild(true);
    view = { x: 0, y: 0, k: 1 }; userZoomed = false; fit();
  });

  document.getElementById('compact').addEventListener('click', () => {
    compactAll = !compactAll;
    select(-1); rebuild(true);
    userZoomed = false; fit();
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
  document.getElementById('fit').addEventListener('click', () => { userZoomed = false; fit(); });

  const search = document.getElementById('search');
  search.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter') return;
    const q = search.value.trim().toLowerCase();
    if (!q) return;
    let best = -1;
    // Search visible nodes first, then all nodes across selected scope
    for (const pass of [true, false]) {
      for (let i = 0; i < NODES.length; i++) {
        if (pass && !visible[i]) continue;
        if (!pass && project !== 'ALL' && NODES[i][1] !== project) continue;
        const n = NODES[i];
        if ((n[3] || '').toLowerCase().includes(q) || (n[4] || '').toLowerCase().includes(q)) { best = i; break; }
      }
      if (best >= 0) break;
    }
    if (best >= 0) focusNode(best);
  });

  document.getElementById('legend').innerHTML = [
    ['symbol', 'Fonksiyon / Sınıf'], ['file', 'Dosya'], ['doc', 'Doküman'],
    ['table', 'Tablo'], ['handoff', 'İş Devri'], ['decision', 'Mimari Karar'],
    ['endpoint', 'API Uç Noktası'], ['security', 'Güvenlik Kalkanı']
  ].map(([k, t]) => `<div><i style="background:${COLORS[k]}"></i>${t}</div>`).join('');

  document.getElementById('gen').textContent = 'güncelleme ' + D.generated_at;

  resize();
  rebuild(true);
  renderOverview();
  loop();
  setTimeout(() => { userZoomed = false; fit(); }, 1200);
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
