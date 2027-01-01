"""Offline, zero-CDN interactive HTML5 Software Brain Map visualizer.

Exports CoreMemory's 3-pillar graph (Code Structure + Bi-Temporal Memory +
Security Guards) into a single standalone HTML file with force-directed
layout, blast-radius highlighting, pillar filters, and node inspection.

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from .meta import (
    APP_NAME,
    AUTHOR_DOMAIN,
    AUTHOR_NAME,
    AUTHOR_URL,
    GITHUB_HANDLE,
    GITHUB_URL,
    LICENSE_NAME,
    ORGANIZATION_NAME,
    PRIMARY_DOMAIN,
    PRIMARY_URL,
    VERSION,
)
from .store import BrainStore


def export_brain_html(
    store: BrainStore,
    project_id: str,
    output_path: str | Path,
) -> dict[str, Any]:
    """Generate a standalone offline HTML interactive graph map for `project_id`."""
    nodes_rows = store.conn.execute(
        """
        SELECT node_id, kind, qualname, rel_path, signature, start_line, end_line, content_hash, language
        FROM nodes WHERE project_id = ?
        ORDER BY kind, qualname
        """,
        (project_id,),
    ).fetchall()
    edges_rows = store.conn.execute(
        """
        SELECT src_id, dst_id, relation
        FROM edges WHERE project_id = ?
        """,
        (project_id,),
    ).fetchall()

    node_set = {r["node_id"] for r in nodes_rows}
    nodes_data = [
        {
            "id": r["node_id"],
            "kind": r["kind"],
            "label": r["qualname"].split("::")[-1][:42],
            "qualname": r["qualname"],
            "slice": (
                f"{r['rel_path']}:L{r['start_line']}-L{r['end_line']}"
                if r["rel_path"] and r["start_line"]
                else r["rel_path"]
            ),
            "signature": r["signature"],
            "hash": r["content_hash"],
            "language": r["language"],
        }
        for r in nodes_rows
    ]
    edges_data = [
        {"source": e["src_id"], "target": e["dst_id"], "relation": e["relation"]}
        for e in edges_rows
        if e["src_id"] in node_set and e["dst_id"] in node_set
    ]

    graph_json = json.dumps(
        {"project_id": project_id, "nodes": nodes_data, "edges": edges_data},
        ensure_ascii=False,
    ).replace("</", "<\\/")

    safe_pid = html.escape(project_id)
    doc = f"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{APP_NAME} Brain Map — {safe_pid}</title>
<style>
  :root {{
    --bg: #090d16;
    --panel: rgba(15, 23, 42, 0.92);
    --border: rgba(148, 163, 184, 0.18);
    --text: #e2e8f0;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --sec: #f43f5e;
    --mem: #10b981;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, sans-serif;
    background: radial-gradient(circle at 20% 20%, #0f172a 0%, #060911 100%);
    color: var(--text);
    height: 100vh;
    overflow: hidden;
    display: grid;
    grid-template-rows: 56px 1fr 34px;
  }}
  header {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 18px;
    background: var(--panel);
    border-bottom: 1px solid var(--border);
    gap: 12px;
  }}
  .brand {{ display: flex; align-items: center; gap: 10px; font-weight: 700; letter-spacing: 0.2px; }}
  .badge {{
    font-size: 11px;
    padding: 2px 8px;
    border-radius: 999px;
    background: rgba(56, 189, 248, 0.14);
    color: var(--accent);
    border: 1px solid rgba(56, 189, 248, 0.35);
  }}
  .controls {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  input[type="search"] {{
    background: #0b1220;
    border: 1px solid var(--border);
    color: var(--text);
    padding: 6px 11px;
    border-radius: 7px;
    font-size: 13px;
    width: 210px;
  }}
  button {{
    background: #131c31;
    color: var(--muted);
    border: 1px solid var(--border);
    padding: 6px 11px;
    border-radius: 7px;
    cursor: pointer;
    font-size: 12px;
    transition: all 0.15s ease;
  }}
  button.active, button:hover {{
    color: var(--text);
    border-color: var(--accent);
    background: rgba(56, 189, 248, 0.14);
  }}
  main {{ position: relative; display: grid; grid-template-columns: 1fr 330px; overflow: hidden; }}
  canvas {{ width: 100%; height: 100%; display: block; cursor: grab; }}
  canvas:active {{ cursor: grabbing; }}
  aside {{
    background: var(--panel);
    border-left: 1px solid var(--border);
    padding: 16px;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }}
  .card {{
    background: rgba(11, 18, 32, 0.78);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px;
    font-size: 12.5px;
    line-height: 1.55;
  }}
  .card h3 {{ font-size: 13px; margin-bottom: 6px; color: var(--accent); word-break: break-all; }}
  .kv {{ color: var(--muted); font-size: 12px; margin-top: 4px; word-break: break-word; }}
  .kv strong {{ color: var(--text); }}
  .legend {{ display: grid; grid-template-columns: 1fr 1fr; gap: 6px; font-size: 11.5px; color: var(--muted); }}
  .dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 6px; }}
  footer {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 18px;
    font-size: 11.5px;
    color: var(--muted);
    background: var(--panel);
    border-top: 1px solid var(--border);
  }}
  footer a {{ color: var(--accent); text-decoration: none; margin-left: 8px; }}
  footer a:hover {{ text-decoration: underline; }}
</style>
</head>
<body>
<header>
  <div class="brand">
    <span>{APP_NAME} · Yazılım Beyni Grafı</span>
    <span class="badge">{safe_pid}</span>
  </div>
  <div class="controls">
    <input id="searchBox" type="search" placeholder="Sembol, dosya veya karar ara..." />
    <button class="filter-btn active" data-pillar="all">Tümü</button>
    <button class="filter-btn" data-pillar="code">Kod Grafı</button>
    <button class="filter-btn" data-pillar="memory">Hafıza &amp; Karar</button>
    <button class="filter-btn" data-pillar="security">Güvenlik Kalkanı</button>
  </div>
</header>
<main>
  <canvas id="graphCanvas"></canvas>
  <aside>
    <div class="card">
      <h3>Graf Özeti</h3>
      <div class="kv" id="statsLine">Yükleniyor...</div>
    </div>
    <div class="card" id="inspector">
      <h3>Düğüm İnceleyici</h3>
      <div class="kv">Etki alanını (blast radius), tam satır aralığını ve bağlı güvenlik kurallarını görmek için bir düğüme tıklayın.</div>
    </div>
    <div class="card">
      <h3>Katman Renkleri</h3>
      <div class="legend">
        <div><span class="dot" style="background:#38bdf8"></span>Fonksiyon / Sınıf</div>
        <div><span class="dot" style="background:#818cf8"></span>Dosya / Doküman</div>
        <div><span class="dot" style="background:#f59e0b"></span>Endpoint / Tablo</div>
        <div><span class="dot" style="background:#10b981"></span>Devir / Karar</div>
        <div><span class="dot" style="background:#f43f5e"></span>Güvenlik Kalkanı</div>
      </div>
    </div>
  </aside>
</main>
<footer>
  <div>{APP_NAME} v{VERSION} ({LICENSE_NAME} License) — {AUTHOR_NAME} ({ORGANIZATION_NAME})</div>
  <div>
    <a href="{PRIMARY_URL}" target="_blank" rel="noopener">{PRIMARY_DOMAIN}</a>
    <a href="{AUTHOR_URL}" target="_blank" rel="noopener">{AUTHOR_DOMAIN}</a>
    <a href="{GITHUB_URL}" target="_blank" rel="noopener">{GITHUB_HANDLE}</a>
  </div>
</footer>
<script>
const DATA = {graph_json};
const COLORS = {{
  symbol: "#38bdf8",
  file: "#818cf8",
  doc: "#a78bfa",
  endpoint: "#f59e0b",
  table: "#fb923c",
  handoff: "#10b981",
  decision: "#34d399",
  task: "#2dd4bf",
  error: "#fb7185",
  security: "#f43f5e"
}};
const PILLAR = {{
  symbol: "code", file: "code", doc: "code", endpoint: "code", table: "code",
  handoff: "memory", decision: "memory", task: "memory", error: "memory",
  security: "security"
}};

const canvas = document.getElementById("graphCanvas");
const ctx = canvas.getContext("2d");
let W = 800, H = 600;
function resize() {{
  const rect = canvas.parentElement.getBoundingClientRect();
  W = canvas.width = Math.max(300, rect.width - 330);
  H = canvas.height = Math.max(300, rect.height);
}}
window.addEventListener("resize", resize);
resize();

const nodes = DATA.nodes.map((n, i) => {{
  const angle = (i / Math.max(1, DATA.nodes.length)) * Math.PI * 2;
  const rad = Math.min(W, H) * 0.28;
  return Object.assign({{}}, n, {{
    x: W / 2 + Math.cos(angle) * rad + (Math.random() - 0.5) * 40,
    y: H / 2 + Math.sin(angle) * rad + (Math.random() - 0.5) * 40,
    vx: 0, vy: 0,
    r: n.kind === "security" ? 9 : (n.kind === "file" ? 8 : 6.5)
  }});
}});
const byId = new Map(nodes.map(n => [n.id, n]));
const edges = DATA.edges.map(e => ({{
  source: byId.get(e.source),
  target: byId.get(e.target),
  relation: e.relation
}})).filter(e => e.source && e.target);

document.getElementById("statsLine").innerHTML =
  `<strong>${{nodes.length}}</strong> düğüm · <strong>${{edges.length}}</strong> bağlantı`;

let activeFilter = "all";
let searchTerm = "";
let selected = null;
let camX = 0, camY = 0, zoom = 1;
let draggingNode = null, panning = false, lastMX = 0, lastMY = 0;

function isVisible(n) {{
  if (activeFilter !== "all" && PILLAR[n.kind] !== activeFilter) return false;
  if (searchTerm && !n.qualname.toLowerCase().includes(searchTerm) && !(n.signature || "").toLowerCase().includes(searchTerm)) return false;
  return true;
}}

function stepPhysics() {{
  for (let i = 0; i < nodes.length; i++) {{
    const a = nodes[i];
    for (let j = i + 1; j < nodes.length; j++) {{
      const b = nodes[j];
      let dx = b.x - a.x, dy = b.y - a.y;
      let d2 = dx * dx + dy * dy + 0.1;
      if (d2 < 36000) {{
        const f = 520 / d2;
        a.vx -= dx * f; a.vy -= dy * f;
        b.vx += dx * f; b.vy += dy * f;
      }}
    }}
  }}
  for (const e of edges) {{
    const dx = e.target.x - e.source.x, dy = e.target.y - e.source.y;
    const dist = Math.sqrt(dx * dx + dy * dy) || 1;
    const force = (dist - 88) * 0.008;
    const fx = (dx / dist) * force, fy = (dy / dist) * force;
    e.source.vx += fx; e.source.vy += fy;
    e.target.vx -= fx; e.target.vy -= fy;
  }}
  for (const n of nodes) {{
    if (n === draggingNode) continue;
    n.vx += (W / 2 - n.x) * 0.0009;
    n.vy += (H / 2 - n.y) * 0.0009;
    n.vx *= 0.84; n.vy *= 0.84;
    n.x += n.vx; n.y += n.vy;
  }}
}}

function draw() {{
  stepPhysics();
  ctx.clearRect(0, 0, W, H);
  ctx.save();
  ctx.translate(W / 2 + camX, H / 2 + camY);
  ctx.scale(zoom, zoom);
  ctx.translate(-W / 2, -H / 2);

  const neighborIds = new Set();
  if (selected) {{
    neighborIds.add(selected.id);
    for (const e of edges) {{
      if (e.source.id === selected.id) neighborIds.add(e.target.id);
      if (e.target.id === selected.id) neighborIds.add(e.source.id);
    }}
  }}

  for (const e of edges) {{
    if (!isVisible(e.source) && !isVisible(e.target)) continue;
    const hi = selected && (e.source.id === selected.id || e.target.id === selected.id);
    ctx.beginPath();
    ctx.moveTo(e.source.x, e.source.y);
    ctx.lineTo(e.target.x, e.target.y);
    ctx.strokeStyle = hi ? "#38bdf8" : "rgba(148,163,184,0.18)";
    ctx.lineWidth = hi ? 1.8 : 1;
    ctx.stroke();
  }}

  for (const n of nodes) {{
    const vis = isVisible(n);
    const dim = (selected && !neighborIds.has(n.id)) || !vis;
    ctx.globalAlpha = dim ? 0.16 : 1;
    ctx.beginPath();
    ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2);
    ctx.fillStyle = COLORS[n.kind] || "#94a3b8";
    ctx.fill();
    if (selected && n.id === selected.id) {{
      ctx.lineWidth = 2.5;
      ctx.strokeStyle = "#ffffff";
      ctx.stroke();
    }}
    ctx.font = "11px Inter, Segoe UI, sans-serif";
    ctx.fillStyle = "#cbd5e1";
    ctx.fillText(n.label, n.x + n.r + 4, n.y + 3.5);
  }}
  ctx.globalAlpha = 1;
  ctx.restore();
  requestAnimationFrame(draw);
}}

function screenToWorld(sx, sy) {{
  return {{
    x: (sx - W / 2 - camX) / zoom + W / 2,
    y: (sy - H / 2 - camY) / zoom + H / 2
  }};
}}

function renderInspector(n) {{
  const box = document.getElementById("inspector");
  if (!n) {{
    box.innerHTML = "<h3>Düğüm İnceleyici</h3><div class='kv'>Bir düğüme tıklayın.</div>";
    return;
  }}
  const incoming = edges.filter(e => e.target.id === n.id).map(e => `${{e.relation}} ← ${{e.source.label}}`);
  const outgoing = edges.filter(e => e.source.id === n.id).map(e => `${{e.relation}} → ${{e.target.label}}`);
  box.innerHTML = `
    <h3>${{n.qualname}}</h3>
    <div class="kv"><strong>Tür:</strong> ${{n.kind}}</div>
    ${{n.slice ? `<div class="kv"><strong>Konum (Slice):</strong> ${{n.slice}}</div>` : ""}}
    ${{n.signature ? `<div class="kv"><strong>İmza / Not:</strong> ${{n.signature}}</div>` : ""}}
    ${{n.hash ? `<div class="kv"><strong>Hash:</strong> ${{n.hash}}</div>` : ""}}
    <div class="kv"><strong>Etki Alanı (Gelen ${{incoming.length}}):</strong><br/>${{incoming.slice(0,8).join("<br/>") || "Yok"}}</div>
    <div class="kv"><strong>Bağlantılar (Giden ${{outgoing.length}}):</strong><br/>${{outgoing.slice(0,8).join("<br/>") || "Yok"}}</div>
  `;
}}

canvas.addEventListener("mousedown", ev => {{
  const rect = canvas.getBoundingClientRect();
  const p = screenToWorld(ev.clientX - rect.left, ev.clientY - rect.top);
  lastMX = ev.clientX; lastMY = ev.clientY;
  const hit = nodes.find(n => Math.hypot(n.x - p.x, n.y - p.y) <= n.r + 5);
  if (hit) {{
    draggingNode = hit;
    selected = hit;
    renderInspector(hit);
  }} else {{
    panning = true;
    selected = null;
    renderInspector(null);
  }}
}});
window.addEventListener("mousemove", ev => {{
  if (draggingNode) {{
    const rect = canvas.getBoundingClientRect();
    const p = screenToWorld(ev.clientX - rect.left, ev.clientY - rect.top);
    draggingNode.x = p.x; draggingNode.y = p.y;
  }} else if (panning) {{
    camX += ev.clientX - lastMX;
    camY += ev.clientY - lastMY;
    lastMX = ev.clientX; lastMY = ev.clientY;
  }}
}});
window.addEventListener("mouseup", () => {{ draggingNode = null; panning = false; }});
canvas.addEventListener("wheel", ev => {{
  ev.preventDefault();
  zoom = Math.min(3.5, Math.max(0.3, zoom * (ev.deltaY < 0 ? 1.1 : 0.9)));
}}, {{ passive: false }});

document.getElementById("searchBox").addEventListener("input", ev => {{
  searchTerm = ev.target.value.trim().toLowerCase();
}});
document.querySelectorAll(".filter-btn").forEach(btn => {{
  btn.addEventListener("click", () => {{
    document.querySelectorAll(".filter-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    activeFilter = btn.dataset.pillar;
  }});
}});

draw();
</script>
</body>
</html>
"""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding="utf-8")
    return {
        "project_id": project_id,
        "output_path": str(out),
        "node_count": len(nodes_data),
        "edge_count": len(edges_data),
    }
