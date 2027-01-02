"""A skeleton snapshot replaces the Hub code graph and leaves memory records unchanged."""

from __future__ import annotations

import hashlib
import json
import threading
import urllib.error
from pathlib import Path
from typing import Any

import pytest

from corememory.graph_indexer import GraphIndexer
from corememory.hub_server import create_hub_server, ingest_sync_batch
from corememory.store import STRUCTURAL_KINDS, STRUCTURAL_RELATIONS, BrainStore
from corememory.sync_client import HybridSyncClient

CLIENT = HybridSyncClient("http://127.0.0.1:9", "synthetic-token")
OLD = "def keep():\n    return gone()\n\n\ndef gone():\n    return 1\n"
NEW = "def keep():\n    return fresh()\n\n\ndef fresh():\n    return 1\n"


def _snapshot(tmp_path: Path, project: str, source: str) -> dict[str, Any]:
    root = tmp_path / project
    root.mkdir(exist_ok=True)
    (root / "a.py").write_text(source, encoding="utf-8")
    with BrainStore(tmp_path / f"{project}.db") as local:
        GraphIndexer(local).index_project(project, root)
        return CLIENT.export_project_skeleton(local, project)


def _push(hub: BrainStore, *items: dict[str, Any]) -> dict[str, Any]:
    return ingest_sync_batch(hub, list(items), authenticated_agent="tester")


def _symbols(hub: BrainStore, project: str) -> set[str]:
    rows = hub.conn.execute(
        "SELECT qualname FROM nodes WHERE project_id = ? AND kind = 'symbol'", (project,)
    )
    return {r["qualname"] for r in rows}


def _graph(hub: BrainStore, project: str) -> tuple[set[str], set[tuple[str, str, str]]]:
    nodes = hub.conn.execute("SELECT node_id, kind FROM nodes WHERE project_id = ?", (project,))
    edges = hub.conn.execute(
        "SELECT src_id, dst_id, relation FROM edges WHERE project_id = ?", (project,)
    )
    return (
        {n["node_id"] for n in nodes if n["kind"] in STRUCTURAL_KINDS},
        {tuple(e) for e in edges if e["relation"] in STRUCTURAL_RELATIONS},
    )


def _records(hub: BrainStore) -> dict[str, list[tuple[Any, ...]]]:
    """Everything that is not the code graph, compared row by row."""
    kinds = ",".join(f"'{k}'" for k in STRUCTURAL_KINDS)
    relations = ",".join(f"'{r}'" for r in STRUCTURAL_RELATIONS)
    queries = {
        "events": "SELECT * FROM memory_events ORDER BY event_id",
        "scans": "SELECT * FROM security_scans ORDER BY scan_id",
        "leases": "SELECT * FROM work_leases ORDER BY lease_id",
        "nodes": f"SELECT * FROM nodes WHERE kind NOT IN ({kinds}) ORDER BY node_id",
        "links": f"SELECT * FROM edges WHERE relation NOT IN ({relations}) ORDER BY edge_id",
        "search": f"SELECT * FROM memory_fts WHERE entry_kind NOT IN ({kinds}) ORDER BY entry_id",
    }
    return {name: [tuple(r) for r in hub.conn.execute(sql)] for name, sql in queries.items()}


@pytest.fixture()
def hub(tmp_path: Path):
    with BrainStore(tmp_path / "hub.db") as store:
        _push(store, _snapshot(tmp_path, "demo", OLD), _snapshot(tmp_path, "other", OLD))
        for event_type in ("handoff", "decision", "error", "task"):
            store.record_event(
                "demo", event_type=event_type, title=f"{event_type} title", summary="Summary",
                event_id=f"ev-{event_type}", touched_targets=["a.py::keep", "a.py::gone"],
            )
        for name in ("keep", "gone"):
            store.record_security_scan(
                "demo", rel_path="a.py", symbol_name=name, severity="high", status="guard",
                guard_rule=f"Rule for {name}", scan_id=f"sec-{name}",
            )
        store.manage_lease("demo", branch="main", agent_id="tester", target_scope="a.py", action="acquire")
        yield store


def test_snapshot_replaces_only_the_code_graph(hub: BrainStore, tmp_path: Path) -> None:
    before, other = _records(hub), _graph(hub, "other")
    assert all(before.values())
    snapshot = _snapshot(tmp_path, "demo", NEW)
    result = _push(hub, snapshot)

    assert result["skeleton_nodes_removed"] == 1
    assert _symbols(hub, "demo") == {"a.py::keep", "a.py::fresh"}
    assert _graph(hub, "demo") == (
        {n["node_id"] for n in snapshot["payload"]["nodes"]},
        {(e["src_id"], e["dst_id"], e["relation"]) for e in snapshot["payload"]["edges"]},
    )
    assert not hub.conn.execute(
        "SELECT 1 FROM memory_fts WHERE project_id = 'demo' AND title = 'a.py::gone'"
    ).fetchall()
    assert _records(hub) == before
    assert _graph(hub, "other") == other
    assert hub.query_graph("demo", "keep")["governance_and_security"]


def test_removed_call_disappears_when_both_symbols_stay(hub: BrainStore, tmp_path: Path) -> None:
    assert hub.query_graph("demo", "gone")["upstream_impact"]
    _push(hub, _snapshot(tmp_path, "demo", OLD.replace("return gone()", "return 2")))
    callers = [u for u in hub.query_graph("demo", "gone")["upstream_impact"] if u["relation"] == "CALLS"]
    assert callers == []


def test_rule_applies_again_when_symbol_returns(hub: BrainStore, tmp_path: Path) -> None:
    _push(hub, _snapshot(tmp_path, "demo", NEW))
    _push(hub, _snapshot(tmp_path, "demo", OLD))
    rules = [g["rule_or_note"] for g in hub.query_graph("demo", "gone")["governance_and_security"]]
    assert "Rule for gone" in rules


@pytest.mark.parametrize(
    ("payload_type", "payload"),
    [
        ("graph_skeleton_delta", {"updated_files": ["a.py"], "deleted_files": []}),
        ("graph_skeleton_snapshot", {"nodes": [], "edges": []}),
        ("graph_skeleton_snapshot", {}),
    ],
)
def test_delta_and_empty_snapshot_remove_nothing(
    hub: BrainStore, payload_type: str, payload: dict[str, Any]
) -> None:
    before = _graph(hub, "demo")
    _push(hub, {"project_id": "demo", "payload_type": payload_type, "payload": payload})
    assert _graph(hub, "demo") == before


def test_failed_snapshot_keeps_the_old_graph(hub: BrainStore, tmp_path: Path) -> None:
    before = _graph(hub, "demo")
    snapshot = _snapshot(tmp_path, "demo", NEW)
    snapshot["payload"]["nodes"][-1]["start_line"] = "not a number"
    with pytest.raises(ValueError):
        _push(hub, snapshot)
    hub.conn.rollback()  # the request handler closes the connection, which does the same
    assert _graph(hub, "demo") == before


def _item(project: str, count: int, kind: str = "graph_skeleton_snapshot") -> dict[str, Any]:
    nodes = [
        {"kind": "symbol", "qualname": f"a.py::f{i}", "rel_path": "a.py"} for i in range(count)
    ]
    return {"project_id": project, "payload_type": kind, "payload": {"nodes": nodes, "edges": []}}


@pytest.fixture()
def tenant(tmp_path: Path):
    """Push to a real Hub as a tenant with a quota of 10 nodes."""
    token = "synthetic-tenant-token"
    registry = tmp_path / "tenants" / "registry.json"
    registry.parent.mkdir()
    entry = {"token_sha256": hashlib.sha256(token.encode()).hexdigest(), "can_write": True}
    registry.write_text(
        json.dumps({"tenants": {"acme": {"max_nodes": 10, "tokens": [entry]}}}), encoding="utf-8"
    )
    server = create_hub_server(
        host="127.0.0.1", port=0, db_path=tmp_path / "main.db", writer_tokens="owner:synthetic-owner"
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = HybridSyncClient(f"http://127.0.0.1:{server.server_address[1]}", token)

    def push(*items: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        try:
            return 200, client._request("POST", "/api/v1/sync/push", {"items": list(items)})
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    yield push, lambda: client._request("GET", "/api/v1/whoami")["current_nodes"]
    server.shutdown()
    server.server_close()


def test_quota_does_not_count_the_replaced_graph(tenant) -> None:
    push, current_nodes = tenant
    assert push(_item("demo", 8))[0] == 200
    assert push(_item("demo", 8))[0] == 200
    assert push(_item("demo", 10))[0] == 200  # exactly at the limit
    status, error = push(_item("demo", 11))
    assert (status, error["error"]) == (403, "tenant_node_quota_exceeded")
    assert (error["current_nodes"], error["requested_total_nodes"]) == (10, 11)
    assert current_nodes() == 10


def test_quota_still_counts_everything_else(tenant) -> None:
    push, current_nodes = tenant
    handoff = {
        "project_id": "demo", "payload_type": "memory_handoff",
        "payload": {"event_id": "ev-1", "title": "Title", "summary": "Summary"},
    }
    assert push(_item("demo", 6), handoff)[0] == 200
    assert push(_item("other", 4))[0] == 403  # another project: 7 + 4
    assert push(_item("demo", 4, "graph_skeleton_delta"))[0] == 403  # a delta replaces nothing
    assert push(_item("demo", 10))[0] == 403  # the handoff node stays: 1 + 10
    assert push(_item("demo", 9))[0] == 200
    assert push(_item("demo", 5), _item("demo", 5))[0] == 403  # no discount for a repeated project
    assert current_nodes() == 10
