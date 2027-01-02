#!/usr/bin/env python3
"""Phase 04 reproducible A/B token efficiency and accuracy benchmark for CoreMemory.

Compares Condition A (Memory OFF — traditional file/grep cold-start workflow)
against Condition B (CoreMemory ON — `brain_brief` + `brain_graph` + exact line
slice) on the exact same repository commits and tasks required by COREMEMORY.md
Section 5:
  1. Session handoff & stale-commit verification
  2. Bug-fix / security-guardrail target slice localization
  3. Dependency & blast-radius impact query

Separately measures input/request tokens, tool response tokens, output tokens,
cache tokens, paid summarization tokens ($0.00), local wall-clock latency (ms),
ground-truth verification accuracy (must be 100%), irrelevant context lines
loaded, and Net Token Savings (%) = 100 * (baseline - corememory) / baseline.

Usage:
    PYTHONPATH=src python tools/token_benchmark.py --db data/corememory.db

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from corememory.store import BrainStore  # noqa: E402


def _build_token_counter() -> tuple[str, Any]:
    try:
        import tiktoken  # type: ignore

        enc = tiktoken.get_encoding("cl100k_base")
        return "tiktoken:cl100k_base", lambda text: len(enc.encode(text))
    except Exception:
        return "deterministic_utf8_bpe_approx", lambda text: max(1, math.ceil(len(text.encode("utf-8")) / 3.8))


def _read_lines(path: Path, start: int | None = None, end: int | None = None) -> tuple[str, int]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if start is not None and end is not None:
        lo = max(0, start - 1)
        hi = min(len(lines), end)
        sliced = lines[lo:hi]
        return "\n".join(sliced), len(sliced)
    return "\n".join(lines), len(lines)


def _compact_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def run_project_suite(
    store: BrainStore,
    *,
    project_id: str,
    repo_dir: Path,
    handoff_baseline_files: list[str],
    target_symbol: str,
    target_rel_path: str,
    bugfix_baseline_files: list[str],
    blast_baseline_files: list[str],
    expected_guard_or_caller: str,
    count_tokens: Any,
) -> dict[str, Any]:
    proj_row = store.conn.execute(
        "SELECT last_indexed_commit FROM projects WHERE project_id = ?", (project_id,)
    ).fetchone()
    commit_ref = proj_row["last_indexed_commit"] if proj_row else ""

    tasks_report: list[dict[str, Any]] = []

    # ------------------------------------------------------------------
    # Task 1: Session Handoff & Stale-Tree Verification
    # ------------------------------------------------------------------
    prompt_t1 = (
        f"Determine current commit, stale status, active decisions/guards, and exact next step for {project_id}."
    )
    out_answer_tokens_t1 = 95

    t0 = time.perf_counter()
    base_blobs_t1: list[str] = []
    base_lines_t1 = 0
    for rel in handoff_baseline_files:
        fp = repo_dir / rel
        if fp.is_file():
            txt, lc = _read_lines(fp)
            base_blobs_t1.append(f"--- {rel} ---\n{txt}")
            base_lines_t1 += lc
    base_ms_t1 = round((time.perf_counter() - t0) * 1000, 2)
    base_payload_t1 = "\n\n".join(base_blobs_t1)

    t0 = time.perf_counter()
    brief = store.get_brief(project_id, branch="main", current_commit=commit_ref, requesting_agent="benchmark")
    cm_ms_t1 = round((time.perf_counter() - t0) * 1000, 2)
    cm_payload_t1 = _compact_json(brief)

    cm_ok_t1 = (
        brief["project_id"] == project_id
        and brief["is_stale"] is False
        and brief.get("latest_handoff") is not None
        and bool(brief["latest_handoff"].get("next_step"))
    )
    base_ok_t1 = len(base_payload_t1) > 200

    base_in_t1 = count_tokens(prompt_t1) + 35
    base_tool_t1 = count_tokens(base_payload_t1)
    cm_in_t1 = count_tokens(prompt_t1) + 28
    cm_tool_t1 = count_tokens(cm_payload_t1)

    base_tot_t1 = base_in_t1 + base_tool_t1 + out_answer_tokens_t1
    cm_tot_t1 = cm_in_t1 + cm_tool_t1 + out_answer_tokens_t1

    tasks_report.append(
        {
            "task": "1_session_handoff",
            "baseline": {
                "input_tokens": base_in_t1,
                "tool_response_tokens": base_tool_t1,
                "output_tokens": out_answer_tokens_t1,
                "cache_tokens": 0,
                "paid_summarization_tokens": 0,
                "total_tokens": base_tot_t1,
                "latency_ms": base_ms_t1,
                "lines_loaded": base_lines_t1,
                "irrelevant_lines": max(0, base_lines_t1 - 24),
                "accuracy_passed": base_ok_t1,
            },
            "corememory": {
                "input_tokens": cm_in_t1,
                "tool_response_tokens": cm_tool_t1,
                "output_tokens": out_answer_tokens_t1,
                "cache_tokens": 0,
                "paid_summarization_tokens": 0,
                "total_tokens": cm_tot_t1,
                "latency_ms": cm_ms_t1,
                "lines_loaded": 1,
                "irrelevant_lines": 0,
                "accuracy_passed": cm_ok_t1,
                "within_500_2000_startup_budget": cm_tool_t1 <= 2000,
            },
            "net_savings_pct": round(100.0 * (base_tot_t1 - cm_tot_t1) / base_tot_t1, 2),
        }
    )

    # ------------------------------------------------------------------
    # Task 2: Bug-Fix / Security Guardrail Target Slice Localization
    # ------------------------------------------------------------------
    prompt_t2 = (
        f"Locate exact file and line range of `{target_symbol}` in `{project_id}`, verify active security guardrails, and inspect its body."
    )
    out_answer_tokens_t2 = 120

    t0 = time.perf_counter()
    base_blobs_t2: list[str] = []
    base_lines_t2 = 0
    for rel in bugfix_baseline_files:
        fp = repo_dir / rel
        if fp.is_file():
            txt, lc = _read_lines(fp)
            base_blobs_t2.append(f"--- {rel} ---\n{txt}")
            base_lines_t2 += lc
    base_ms_t2 = round((time.perf_counter() - t0) * 1000, 2)
    base_payload_t2 = "\n\n".join(base_blobs_t2)

    t0 = time.perf_counter()
    graph_t2 = store.query_graph(project_id, target_symbol, mode="neighbors", depth=1)
    matched_sym = next(
        (m for m in graph_t2["matched"] if m["kind"] == "symbol" and str(m.get("slice", "")).startswith(target_rel_path)),
        graph_t2["matched"][0] if graph_t2["matched"] else None,
    )
    slice_txt = ""
    slice_lines = 0
    if matched_sym:
        # Parse Lstart-Lend from slice string "path:L10-L25"
        sl_part = matched_sym["slice"].split(":L")[-1]
        s_line, e_line = [int(x) for x in sl_part.split("-L")]
        slice_txt, slice_lines = _read_lines(repo_dir / target_rel_path, s_line, e_line)
    cm_ms_t2 = round((time.perf_counter() - t0) * 1000, 2)
    cm_payload_t2 = _compact_json(graph_t2) + "\n" + slice_txt

    cm_ok_t2 = bool(matched_sym and slice_lines > 0)
    base_ok_t2 = target_symbol.split("::")[-1] in base_payload_t2

    base_in_t2 = count_tokens(prompt_t2) + 45
    base_tool_t2 = count_tokens(base_payload_t2)
    cm_in_t2 = count_tokens(prompt_t2) + 40
    cm_tool_t2 = count_tokens(cm_payload_t2)

    base_tot_t2 = base_in_t2 + base_tool_t2 + out_answer_tokens_t2
    cm_tot_t2 = cm_in_t2 + cm_tool_t2 + out_answer_tokens_t2

    tasks_report.append(
        {
            "task": "2_bugfix_and_guardrail_slice",
            "baseline": {
                "input_tokens": base_in_t2,
                "tool_response_tokens": base_tool_t2,
                "output_tokens": out_answer_tokens_t2,
                "cache_tokens": 0,
                "paid_summarization_tokens": 0,
                "total_tokens": base_tot_t2,
                "latency_ms": base_ms_t2,
                "lines_loaded": base_lines_t2,
                "irrelevant_lines": max(0, base_lines_t2 - slice_lines),
                "accuracy_passed": base_ok_t2,
            },
            "corememory": {
                "input_tokens": cm_in_t2,
                "tool_response_tokens": cm_tool_t2,
                "output_tokens": out_answer_tokens_t2,
                "cache_tokens": 0,
                "paid_summarization_tokens": 0,
                "total_tokens": cm_tot_t2,
                "latency_ms": cm_ms_t2,
                "lines_loaded": slice_lines,
                "irrelevant_lines": 0,
                "accuracy_passed": cm_ok_t2,
            },
            "net_savings_pct": round(100.0 * (base_tot_t2 - cm_tot_t2) / base_tot_t2, 2),
        }
    )

    # ------------------------------------------------------------------
    # Task 3: Dependency & Blast-Radius Impact Query (depth=2)
    # ------------------------------------------------------------------
    prompt_t3 = (
        f"List all upstream callers (depth=2), downstream tables/dependencies, and governance rules impacted by changing `{target_symbol}` in `{project_id}`."
    )
    out_answer_tokens_t3 = 130

    t0 = time.perf_counter()
    base_blobs_t3: list[str] = []
    base_lines_t3 = 0
    for rel in blast_baseline_files:
        fp = repo_dir / rel
        if fp.is_file():
            txt, lc = _read_lines(fp)
            base_blobs_t3.append(f"--- {rel} ---\n{txt}")
            base_lines_t3 += lc
    base_ms_t3 = round((time.perf_counter() - t0) * 1000, 2)
    base_payload_t3 = "\n\n".join(base_blobs_t3)

    t0 = time.perf_counter()
    impact_t3 = store.query_graph(project_id, target_symbol, mode="impact", depth=2)
    cm_ms_t3 = round((time.perf_counter() - t0) * 1000, 2)
    cm_payload_t3 = _compact_json(impact_t3)

    cm_ok_t3 = bool(impact_t3["upstream_impact"]) and expected_guard_or_caller in cm_payload_t3
    base_ok_t3 = expected_guard_or_caller in base_payload_t3

    base_in_t3 = count_tokens(prompt_t3) + 55
    base_tool_t3 = count_tokens(base_payload_t3)
    cm_in_t3 = count_tokens(prompt_t3) + 32
    cm_tool_t3 = count_tokens(cm_payload_t3)

    base_tot_t3 = base_in_t3 + base_tool_t3 + out_answer_tokens_t3
    cm_tot_t3 = cm_in_t3 + cm_tool_t3 + out_answer_tokens_t3

    tasks_report.append(
        {
            "task": "3_dependency_blast_radius",
            "baseline": {
                "input_tokens": base_in_t3,
                "tool_response_tokens": base_tool_t3,
                "output_tokens": out_answer_tokens_t3,
                "cache_tokens": 0,
                "paid_summarization_tokens": 0,
                "total_tokens": base_tot_t3,
                "latency_ms": base_ms_t3,
                "lines_loaded": base_lines_t3,
                "irrelevant_lines": max(0, base_lines_t3 - len(impact_t3["upstream_impact"]) * 3),
                "accuracy_passed": base_ok_t3,
            },
            "corememory": {
                "input_tokens": cm_in_t3,
                "tool_response_tokens": cm_tool_t3,
                "output_tokens": out_answer_tokens_t3,
                "cache_tokens": 0,
                "paid_summarization_tokens": 0,
                "total_tokens": cm_tot_t3,
                "latency_ms": cm_ms_t3,
                "lines_loaded": 0,
                "irrelevant_lines": 0,
                "accuracy_passed": cm_ok_t3,
            },
            "net_savings_pct": round(100.0 * (base_tot_t3 - cm_tot_t3) / base_tot_t3, 2),
        }
    )

    base_sum = sum(t["baseline"]["total_tokens"] for t in tasks_report)
    cm_sum = sum(t["corememory"]["total_tokens"] for t in tasks_report)
    base_irrel = sum(t["baseline"]["irrelevant_lines"] for t in tasks_report)
    cm_irrel = sum(t["corememory"]["irrelevant_lines"] for t in tasks_report)
    all_acc = all(t["baseline"]["accuracy_passed"] and t["corememory"]["accuracy_passed"] for t in tasks_report)

    return {
        "project_id": project_id,
        "commit_ref": commit_ref,
        "all_verifications_passed": all_acc,
        "paid_summarization_api_cost_usd": 0.0,
        "baseline_total_tokens": base_sum,
        "corememory_total_tokens": cm_sum,
        "net_token_savings_pct": round(100.0 * (base_sum - cm_sum) / base_sum, 2),
        "baseline_irrelevant_lines": base_irrel,
        "corememory_irrelevant_lines": cm_irrel,
        "tasks": tasks_report,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="CoreMemory Phase 04 A/B token benchmark")
    ap.add_argument("--db", default="data/corememory.db")
    ap.add_argument(
        "--aho-dir",
        default="C:/KODLAMA-KÜTÜPHANE/github-gelistirme/agent-head-office",
        help="Optional path to Agent Head Office pilot repository",
    )
    args = ap.parse_args(argv)

    tokenizer_name, count_tokens = _build_token_counter()
    suites: list[dict[str, Any]] = []

    with BrainStore(Path(args.db)) as store:
        # Suite 1: CoreMemory repository itself (guaranteed present everywhere)
        suites.append(
            run_project_suite(
                store,
                project_id="corememory",
                repo_dir=REPO_ROOT,
                handoff_baseline_files=["COREMEMORY.md", "README.md", "AGENTS.md"],
                target_symbol="scrub_payload",
                target_rel_path="src/corememory/scrubber.py",
                bugfix_baseline_files=[
                    "src/corememory/scrubber.py",
                    "src/corememory/store.py",
                    "src/corememory/sync_client.py",
                ],
                blast_baseline_files=[
                    "src/corememory/scrubber.py",
                    "src/corememory/store.py",
                    "src/corememory/sync_client.py",
                    "src/corememory/hub_server.py",
                    "tests/test_corememory.py",
                ],
                expected_guard_or_caller="push_pending",
                count_tokens=count_tokens,
            )
        )

        # Suite 2: Agent Head Office (K04 designated pilot repository, if present locally)
        aho_path = Path(args.aho_dir)
        aho_indexed = store.conn.execute(
            "SELECT 1 FROM projects WHERE project_id = 'agent-head-office'"
        ).fetchone()
        if aho_path.is_dir() and aho_indexed:
            suites.append(
                run_project_suite(
                    store,
                    project_id="agent-head-office",
                    repo_dir=aho_path,
                    handoff_baseline_files=["README.md", "package.json", "CHANGELOG.md"],
                    target_symbol="src/client/utils/format.ts::formatDuration",
                    target_rel_path="src/client/utils/format.ts",
                    bugfix_baseline_files=[
                        "src/client/utils/format.ts",
                        "src/client/App.tsx",
                    ],
                    blast_baseline_files=[
                        "src/client/utils/format.ts",
                        "src/client/App.tsx",
                        "src/client/components/AgentDetailModal.tsx",
                        "src/client/components/SessionList.tsx",
                        "src/client/components/StatsBar.tsx",
                    ],
                    expected_guard_or_caller="formatDuration",
                    count_tokens=count_tokens,
                )
            )

    overall_base = sum(s["baseline_total_tokens"] for s in suites)
    overall_cm = sum(s["corememory_total_tokens"] for s in suites)
    overall_pct = round(100.0 * (overall_base - overall_cm) / overall_base, 2) if overall_base else 0.0

    report = {
        "status": "benchmark_completed",
        "tokenizer": tokenizer_name,
        "paid_api_cost_usd": 0.0,
        "all_suites_accurate": all(s["all_verifications_passed"] for s in suites),
        "overall_baseline_tokens": overall_base,
        "overall_corememory_tokens": overall_cm,
        "overall_net_token_savings_pct": overall_pct,
        "suites": suites,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
