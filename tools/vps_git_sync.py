#!/usr/bin/env python3
"""Safe fast-forward-only Git sync helper for the CoreMemory VPS working copy.

Fetches `origin/<branch>` and fast-forwards local `HEAD` only if the working tree
is completely clean. Never discards or overwrites uncommitted local changes.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path
from typing import Any


def _run_git(repo_dir: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def sync_repo(repo_dir: Path, *, remote: str = "origin", branch: str = "main") -> dict[str, Any]:
    st = _run_git(repo_dir, "status", "--porcelain")
    if st.returncode != 0:
        return {"status": "error", "step": "status", "detail": st.stderr.strip()}
    if st.stdout.strip():
        return {"status": "skipped_dirty", "reason": "working_tree_not_clean"}

    before = _run_git(repo_dir, "rev-parse", "--short", "HEAD").stdout.strip()
    ft = _run_git(repo_dir, "fetch", "--prune", remote, branch)
    if ft.returncode != 0:
        return {"status": "error", "step": "fetch", "detail": ft.stderr.strip()}

    target = f"{remote}/{branch}"
    remote_sha = _run_git(repo_dir, "rev-parse", "--short", target).stdout.strip()
    if before == remote_sha:
        return {"status": "up_to_date", "commit": before}

    mg = _run_git(repo_dir, "merge", "--ff-only", target)
    if mg.returncode != 0:
        return {
            "status": "skipped_non_ff",
            "local_commit": before,
            "remote_commit": remote_sha,
            "detail": mg.stderr.strip(),
        }

    after = _run_git(repo_dir, "rev-parse", "--short", "HEAD").stdout.strip()
    return {"status": "updated", "from_commit": before, "to_commit": after}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Safe fast-forward Git sync for CoreMemory VPS")
    ap.add_argument("--repo-dir", default=".", help="Path to local Git repository")
    ap.add_argument("--remote", default="origin", help="Git remote name")
    ap.add_argument("--branch", default="main", help="Git branch name")
    args = ap.parse_args(argv)

    out = sync_repo(Path(args.repo_dir).resolve(), remote=args.remote, branch=args.branch)
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out.get("status") != "error" else 1


if __name__ == "__main__":
    raise SystemExit(main())
