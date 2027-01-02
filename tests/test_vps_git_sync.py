from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import vps_git_sync  # noqa: E402


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True)
    return res.stdout.strip()


def test_vps_git_sync_fast_forward_and_dirty_skip(tmp_path: Path) -> None:
    remote = tmp_path / "remote.git"
    seed = tmp_path / "seed"
    vps = tmp_path / "vps"

    subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(remote), str(seed)], check=True, capture_output=True)
    _git(seed, "config", "user.name", "Test")
    _git(seed, "config", "user.email", "test@example.com")
    (seed / "README.md").write_text("v1\n", encoding="utf-8")
    _git(seed, "add", "README.md")
    _git(seed, "commit", "-m", "init")
    _git(seed, "branch", "-M", "main")
    _git(seed, "push", "-u", "origin", "main")

    subprocess.run(["git", "clone", "-b", "main", str(remote), str(vps)], check=True, capture_output=True)

    # Already up to date
    res1 = vps_git_sync.sync_repo(vps)
    assert res1["status"] == "up_to_date"

    # Push new commit from seed -> vps fast-forwards cleanly
    (seed / "README.md").write_text("v2\n", encoding="utf-8")
    _git(seed, "add", "README.md")
    _git(seed, "commit", "-m", "v2")
    _git(seed, "push", "origin", "main")

    res2 = vps_git_sync.sync_repo(vps)
    assert res2["status"] == "updated"
    assert (vps / "README.md").read_text(encoding="utf-8") == "v2\n"

    # Dirty working tree is safely skipped
    (vps / "README.md").write_text("dirty\n", encoding="utf-8")
    res3 = vps_git_sync.sync_repo(vps)
    assert res3["status"] == "skipped_dirty"
    assert (vps / "README.md").read_text(encoding="utf-8") == "dirty\n"
