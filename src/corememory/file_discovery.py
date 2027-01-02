"""Project file discovery that honours `.gitignore` and prunes directories early.

Inside a Git work tree the file list comes from `git ls-files`, so nested
`.gitignore` files, `.git/info/exclude` and the global excludes file all apply
exactly as Git applies them (tracked files stay visible even when a pattern
matches them). Outside Git, or when Git is unavailable, a small built-in
`.gitignore` matcher is used. Ignored directories are never descended into.

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path


def _run_git(cwd: Path, *args: str) -> subprocess.CompletedProcess[bytes] | None:
    # GIT_DIR / GIT_INDEX_FILE are set inside Git hooks and would point at another repository.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    try:
        return subprocess.run(
            ["git", "-c", "core.fsmonitor=false", *args],
            cwd=str(cwd),
            capture_output=True,
            timeout=60,
            check=False,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Git did not answer in {cwd}; index not changed") from exc
    except OSError:  # Git is not installed
        return None


def _git_listing(root: Path, skip_names: set[str]) -> list[str] | None:
    """Return Git-visible paths relative to `root`, or None when Git cannot answer."""
    top = _run_git(root, "rev-parse", "--show-toplevel")
    if top is None or top.returncode != 0:
        return None
    toplevel = Path(os.fsdecode(top.stdout).strip())
    if toplevel.resolve() != root.resolve():
        # A project that lives in an ignored folder of an outer repository would list as empty.
        ignored = _run_git(root, "check-ignore", "-q", str(root))
        if ignored is None or ignored.returncode != 1:
            return None
    excludes = [f"--exclude={name}/" for name in sorted(skip_names) if "/" not in name]
    proc = _run_git(
        root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", *excludes
    )
    if proc is None or proc.returncode != 0:
        # Falling back here would change the file set and prune valid files from the graph.
        raise RuntimeError(f"git ls-files failed in {root}; index not changed")
    return sorted({p.decode("utf-8", errors="surrogateescape") for p in proc.stdout.split(b"\0") if p})


def _glob_to_regex(pattern: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(pattern):
        ch = pattern[i]
        if pattern.startswith("**/", i) and (i == 0 or pattern[i - 1] == "/"):
            out.append("(?:.*/)?")
            i += 3
            continue
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
            continue
        if ch == "*":
            out.append("[^/]*")
        elif ch == "?":
            out.append("[^/]")
        elif ch == "[":
            end = pattern.find("]", i + 2)
            if end == -1:
                out.append(re.escape(ch))
            else:
                inner = pattern[i + 1 : end].replace("\\", "\\\\")
                if inner.startswith("!"):
                    inner = "^" + inner[1:]
                out.append(f"[{inner}]")
                i = end
        elif ch == "\\" and i + 1 < len(pattern):
            i += 1
            out.append(re.escape(pattern[i]))
        else:
            out.append(re.escape(ch))
        i += 1
    return "".join(out)


class GitignoreRules:
    """Ordered rules from one `.gitignore`; paths are relative to its directory."""

    def __init__(self, text: str) -> None:
        self.rules: list[tuple[re.Pattern[str], bool, bool]] = []
        for raw in text.splitlines():
            line = raw.rstrip("\r")
            if not line.endswith("\\ "):
                line = line.rstrip()
            if not line or line.startswith("#"):
                continue
            negated = line.startswith("!")
            if negated:
                line = line[1:]
            dir_only = line.endswith("/")
            line = line.rstrip("/")
            if not line:
                continue
            anchored = "/" in line
            body = _glob_to_regex(line.lstrip("/"))
            prefix = "" if anchored else "(?:.*/)?"
            try:
                self.rules.append((re.compile(f"{prefix}{body}"), negated, dir_only))
            except re.error:
                continue

    def verdict(self, rel: str, is_dir: bool) -> bool | None:
        """Return True (ignored), False (re-included) or None (no rule matched)."""
        for regex, negated, dir_only in reversed(self.rules):
            if dir_only and not is_dir:
                continue
            if regex.fullmatch(rel):
                return not negated
        return None


def _is_skipped_dir(name: str, rel: str, skip: set[str]) -> bool:
    return name in skip or rel in skip or name.startswith(".git")


def _inside(path: Path, root: Path) -> bool:
    try:
        return path.resolve().is_relative_to(root)
    except OSError:
        return False


def discover_files(root: Path, skip_dirs: set[str]) -> list[Path]:
    """List project files, pruning `skip_dirs` (names or root-relative paths) and ignored paths."""
    base = root.resolve()
    skip = {s.replace("\\", "/").strip("/") for s in skip_dirs if s.strip("/\\ ")}
    found: list[Path] = []

    def _rel(path: Path) -> str:
        return path.relative_to(base).as_posix()

    def _add(path: Path) -> None:
        # Checked for every file: a Windows junction in a parent folder is not a symlink.
        if path.is_file() and _inside(path, base):
            found.append(path)

    def _collect(folder: Path) -> None:
        listing = _git_listing(folder, skip)
        if listing is None:
            _walk(folder, [])
            return
        pruned: dict[str, bool] = {}
        for entry in listing:
            path = folder / entry.rstrip("/")
            parent = path if entry.endswith("/") else path.parent
            if _has_skipped_parent(parent, pruned):
                continue
            # Nested repositories appear as "name/"; submodules as a path that is a directory.
            if path.is_dir():
                if (
                    path != folder
                    and not path.is_symlink()
                    and not _is_skipped_dir(path.name, _rel(path), skip)
                ):
                    _collect(path)
            else:
                _add(path)

    def _has_skipped_parent(folder: Path, cache: dict[str, bool]) -> bool:
        if folder == base:
            return False
        rel = _rel(folder)
        if rel not in cache:
            cache[rel] = _is_skipped_dir(folder.name, rel, skip) or _has_skipped_parent(
                folder.parent, cache
            )
        return cache[rel]

    def _walk(folder: Path, inherited: list[tuple[Path, GitignoreRules]]) -> None:
        rules = inherited
        ignore_file = folder / ".gitignore"
        if ignore_file.is_file():
            try:
                text = ignore_file.read_text(encoding="utf-8-sig", errors="replace")
                rules = [*inherited, (folder, GitignoreRules(text))]
            except OSError:
                pass

        def _ignored(path: Path, is_dir: bool) -> bool:
            for owner, ruleset in reversed(rules):
                verdict = ruleset.verdict(path.relative_to(owner).as_posix(), is_dir)
                if verdict is not None:
                    return verdict
            return False

        try:
            entries = sorted(os.scandir(folder), key=lambda e: e.name)
        except OSError:
            return
        for entry in entries:
            path = Path(entry.path)
            if entry.is_dir(follow_symlinks=False):
                if _is_skipped_dir(entry.name, _rel(path), skip) or _ignored(path, True):
                    continue
                if (path / ".git").exists():
                    _collect(path)
                else:
                    _walk(path, rules)
            elif not _ignored(path, False):
                _add(path)

    _collect(base)
    return sorted(set(found))
