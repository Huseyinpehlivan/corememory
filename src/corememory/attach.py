"""One-command project onboarding for CoreMemory.

Indexes an existing repository into the local BrainStore, optionally syncs the
skeleton graph to the configured CoreMemory Hub, and idempotently injects the
CoreMemory usage block into project instruction files (`CLAUDE.md`,
`AGENTS.md`, `.cursorrules`).

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from .graph_indexer import GraphIndexer
from .store import BrainStore
from .sync_client import HybridSyncClient, load_local_dotenv

START_MARKER = "<!-- COREMEMORY:START -->"
END_MARKER = "<!-- COREMEMORY:END -->"
DEFAULT_DOC_CANDIDATES = ("CLAUDE.md", "AGENTS.md", ".cursorrules")


def slugify_project_id(repo_path: Path) -> str:
    """Derive a clean lowercase project_id from a directory name."""
    raw = repo_path.resolve().name.lower()
    slug = re.sub(r"[^a-z0-9_-]+", "-", raw).strip("-")
    return slug or "project"


def render_instruction_block(project_id: str, repo_path: Path) -> str:
    """Return the standardized CoreMemory instruction block for AI agents."""
    norm_path = str(repo_path.resolve())
    return "\n".join(
        [
            START_MARKER,
            "## CoreMemory Proje Hafızası / Project Memory",
            f"- **Project ID:** `{project_id}`",
            f"- Oturum başında `corememory` MCP üzerinden `brain_brief(project_id=\"{project_id}\", branch=\"main\")` çağır; boşsa `brain_index(project_id=\"{project_id}\", project_root=r\"{norm_path}\")` çalıştır.",
            f"- Dosya, fonksiyon, SQL tablosu veya geçmiş karar aramak için `brain_recall(project_id=\"{project_id}\", query=\"...\", kind=\"all\")` kullan (`kind=\"file\"` ile dosya ve son düzenlenme tarihini arayabilirsin).",
            f"- Fonksiyon, sınıf veya endpoint düzenlemeden önce tüm dosyayı okumak yerine `brain_graph(project_id=\"{project_id}\", target=\"...\")` ile tam satır aralığını (`file:Lstart-Lend`), çağıranları ve varsa `SECURITY_GUARD` uyarılarını kontrol et.",
            f"- Önemli adımlardan sonra ve oturumu kapatmadan önce `brain_record` + `brain_sync` ile temizlenmiş devir özeti kaydet (asla `.env`, parola, API anahtarı veya token yazma).",
            END_MARKER,
        ]
    )


def upsert_instruction_file(file_path: Path, block: str) -> str:
    """Insert or update the CoreMemory block in an instruction file idempotently."""
    if file_path.is_file():
        existing = file_path.read_text(encoding="utf-8-sig", errors="replace")
        pattern = re.compile(
            re.escape(START_MARKER) + r".*?" + re.escape(END_MARKER),
            flags=re.DOTALL,
        )
        if pattern.search(existing):
            updated = pattern.sub(lambda _m: block, existing, count=1)
            action = "updated"
        else:
            sep = "\n\n" if existing.strip() else ""
            updated = existing.rstrip() + sep + block + "\n"
            action = "appended"
    else:
        updated = block + "\n"
        action = "created"

    file_path.write_text(updated, encoding="utf-8")
    return action


def resolve_target_files(repo_path: Path, targets: list[str] | None = None) -> list[Path]:
    """Choose which instruction files to create or update inside repo_path."""
    if targets is not None:
        return [repo_path / name for name in targets if name.strip()]

    existing = [repo_path / name for name in DEFAULT_DOC_CANDIDATES if (repo_path / name).is_file()]
    if existing:
        return existing
    return [repo_path / "AGENTS.md", repo_path / "CLAUDE.md"]


def attach_project(
    store: BrainStore,
    repo_path: str | Path,
    *,
    project_id: str = "",
    targets: list[str] | None = None,
    write_docs: bool = True,
    sync_hub: bool = True,
    force_index: bool = False,
    ignored_dirs: set[str] | None = None,
    hub_url: str = "",
    token: str = "",
) -> dict[str, Any]:
    """Index repo_path, update agent instruction files, and optionally sync to Hub."""
    resolved = Path(repo_path).resolve()
    if not resolved.is_dir():
        raise FileNotFoundError(f"Repository directory not found: {resolved}")

    pid = project_id.strip() or slugify_project_id(resolved)
    index_result = GraphIndexer(store).index_project(
        pid,
        str(resolved),
        force=force_index,
        ignored_dirs=ignored_dirs,
    )

    doc_results: list[dict[str, str]] = []
    if write_docs:
        block = render_instruction_block(pid, resolved)
        for doc_path in resolve_target_files(resolved, targets):
            action = upsert_instruction_file(doc_path, block)
            doc_results.append({"file": str(doc_path), "action": action})

    sync_result: dict[str, Any] = {"status": "skipped", "reason": "disabled"}
    if sync_hub:
        dotenv_vals = load_local_dotenv()
        has_url = bool(hub_url.strip() or dotenv_vals.get("COREMEMORY_HUB_URL"))
        has_tok = bool(
            token.strip()
            or dotenv_vals.get("COREMEMORY_HUB_TOKEN")
            or dotenv_vals.get("COREMEMORY_TOKEN")
        )
        if not (has_url and has_tok):
            import os

            has_url = has_url or bool(os.environ.get("COREMEMORY_HUB_URL", "").strip())
            has_tok = has_tok or bool(
                os.environ.get("COREMEMORY_HUB_TOKEN", "").strip()
                or os.environ.get("COREMEMORY_TOKEN", "").strip()
            )

        if has_url and has_tok:
            try:
                client = HybridSyncClient(hub_url=hub_url or None, token=token or None)
                sync_result = {
                    "status": "synced",
                    "detail": client.push_pending(store, project_id=pid, include_skeleton=True),
                }
            except Exception as exc:  # noqa: BLE001 - keep local attach working offline
                sync_result = {"status": "error", "error": str(exc)}
        else:
            sync_result = {"status": "skipped", "reason": "hub_not_configured"}

    return {
        "project_id": pid,
        "repo_path": str(resolved),
        "index": index_result,
        "instruction_files": doc_results,
        "hub_sync": sync_result,
    }
