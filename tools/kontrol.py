"""Repository document and package structure verifier for CoreMemory.

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from pathlib import Path

root = Path(__file__).resolve().parents[1]
files = [
    "README.md",
    "LICENSE",
    ".env.example",
    "pyproject.toml",
    "COREMEMORY.md",
    "AGENTS.md",
    "CLAUDE.md",
    "GEMINI.md",
    "ANTIGRAVITY.md",
    "HERMES.md",
    ".agents/rules/corememory.md",
    "docs/PLAN.md",
    "docs/DENEME.md",
    "docs/BAGLANTI.md",
    "tools/brain_web.py",
    "tools/brain_password.sh",
    "tools/backup_restore.py",
    "tools/token_benchmark.py",
    "tools/tenant_admin.py",
    "tools/connect_agents.py",
    "src/corememory/__init__.py",
    "src/corememory/store.py",
    "src/corememory/graph_indexer.py",
    "src/corememory/mcp_server.py",
    "src/corememory/hub_server.py",
    "src/corememory/sync_client.py",
    "deploy/systemd/corememory.service",
    "deploy/systemd/corememory-brain-web.service",
    "deploy/systemd/corememory-brain-web.timer",
    "deploy/systemd/corememory-backup.service",
    "deploy/systemd/corememory-backup.timer",
    "deploy/nginx/memory.pehlivancore.com.conf",
    "deploy/docker-compose.yml",
]
errors = []
for name in files:
    path = root / name
    if not path.is_file() or not path.read_text(encoding="utf-8-sig").strip():
        errors.append(name)

if "COREMEMORY.md" not in errors:
    body = (root / "COREMEMORY.md").read_text(encoding="utf-8-sig")
    for key in ["Güncel devir özeti", "Açık iş", "Eşitleme", "Oturum geçmişi", "K01"]:
        if key not in body:
            errors.append(key)

if errors:
    raise SystemExit("Eksik dosya veya bölüm: " + ", ".join(errors))

print("Belge ve paket yapı kontrolü geçti. İçerik güncelliği ve uygulama davranışı ayrıca doğrulanmalı.")
