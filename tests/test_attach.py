"""Tests for one-command project onboarding (`corememory attach`)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from corememory.attach import END_MARKER, START_MARKER, attach_project, slugify_project_id  # noqa: E402
from corememory.cli import main as cli_main  # noqa: E402
from corememory.store import BrainStore  # noqa: E402


class AttachProjectTests(unittest.TestCase):
    def test_slugify_project_id(self) -> None:
        self.assertEqual(slugify_project_id(Path("My Cool Project!")), "my-cool-project")
        self.assertEqual(slugify_project_id(Path("aksa")), "aksa")

    def test_attach_updates_existing_claude_md_idempotently(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir).resolve()
            repo = root / "sample-app"
            repo.mkdir()
            (repo / "app.py").write_text("def hello():\n    return 'world'\n", encoding="utf-8")
            claude_md = repo / "CLAUDE.md"
            claude_md.write_text("# Existing Project Rules\n\nKeep tests green.\n", encoding="utf-8")

            with BrainStore(root / "brain.db") as store:
                first = attach_project(store, repo, sync_hub=False)
                second = attach_project(store, repo, sync_hub=False)

            self.assertEqual(first["project_id"], "sample-app")
            self.assertEqual(first["instruction_files"], [{"file": str(claude_md), "action": "appended"}])
            self.assertEqual(second["instruction_files"], [{"file": str(claude_md), "action": "updated"}])
            self.assertFalse((repo / "AGENTS.md").exists())

            text = claude_md.read_text(encoding="utf-8")
            self.assertIn("# Existing Project Rules", text)
            self.assertEqual(text.count(START_MARKER), 1)
            self.assertEqual(text.count(END_MARKER), 1)
            self.assertIn('brain_brief(project_id="sample-app"', text)

    def test_attach_creates_agents_and_claude_when_none_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            repo = root / "fresh-repo"
            repo.mkdir()
            (repo / "main.py").write_text("def run():\n    pass\n", encoding="utf-8")

            rc = cli_main(
                [
                    "--db",
                    str(root / "brain.db"),
                    "attach",
                    str(repo),
                    "--no-sync",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue((repo / "AGENTS.md").is_file())
            self.assertTrue((repo / "CLAUDE.md").is_file())

    def test_attach_no_docs_skips_instruction_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            repo = root / "quiet-repo"
            repo.mkdir()
            (repo / "lib.py").write_text("x = 1\n", encoding="utf-8")

            with BrainStore(root / "brain.db") as store:
                res = attach_project(store, repo, write_docs=False, sync_hub=False)

            self.assertEqual(res["instruction_files"], [])
            self.assertFalse((repo / "AGENTS.md").exists())
            self.assertFalse((repo / "CLAUDE.md").exists())

    def test_attach_enables_file_recall_with_last_modified_at(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            repo = root / "search-repo"
            repo.mkdir()
            (repo / "yetki_kontrol.py").write_text("def check_auth():\n    return True\n", encoding="utf-8")

            with BrainStore(root / "brain.db") as store:
                attach_project(store, repo, write_docs=False, sync_hub=False)
                hits = store.recall("search-repo", "yetki_kontrol", kind="file", limit=5)

            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["kind"], "file")
            self.assertEqual(hits[0]["title"], "yetki_kontrol.py")
            self.assertIn("last_modified_at", hits[0])


if __name__ == "__main__":
    unittest.main()
