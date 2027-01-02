"""Run from a checkout with python tests/test_handoff_demo.py (Python 3.11+)."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class HandoffDemo(unittest.TestCase):
    def test_offline_handoff(self):
        src = Path(__file__).resolve().parents[1] / "src"
        env = dict(os.environ, PYTHONPATH=str(src), PYTHONUTF8="1")
        with tempfile.TemporaryDirectory() as work:
            def cli(*args):
                # A fresh interpreter per call makes the DB the only shared state.
                result = subprocess.run(
                    [sys.executable, "-B", "-S", "-m", "corememory", "--db", "demo.db", *args],
                    cwd=work, env=env, stdout=subprocess.PIPE, encoding="utf-8",
                    check=True, timeout=30,
                )
                return json.loads(result.stdout)

            def brief(project, revision):
                return cli("brief", project, "--agent", "agent-b", "--branch", "feature-search",
                           "--commit", revision)

            task = "Write an empty-query test"
            event = [
                "record", "demo-a", "--type", "handoff", "--title", "Search",
                "--summary", "Regular search passed. Empty query untested.",
                "--agent", "agent-a", "--branch", "feature-search", "--commit", "demo-001",
                "--next-step", task, "--event-id", "ev-001",
            ]
            self.assertEqual(cli(*event)["status"], "recorded")
            print("1/5  Agent A | Devir kaydedildi / Handoff saved")
            current = brief("demo-a", "demo-001")
            self.assertFalse(current["is_stale"])
            self.assertEqual(current["latest_handoff"]["next_step"], task)
            print("2/5  Agent B | Boş sorgu için test yaz /", current["latest_handoff"]["next_step"])
            self.assertIsNone(brief("demo-b", "demo-001")["latest_handoff"])
            print("3/5  demo-b  | Kayıt yok / No handoff in the other project")
            self.assertTrue(brief("demo-a", "demo-002")["is_stale"])
            print("4/5  demo-002 | Sürüm değişti / Previous handoff marked stale")
            self.assertEqual(cli(*event)["status"], "duplicate_ignored")
            self.assertEqual(brief("demo-a", "demo-001")["graph_summary"]["handoff"], 1)
            print("5/5  ev-001  | Tek kayıt / Duplicate ignored")


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    unittest.main()
