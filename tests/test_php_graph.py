"""PHP graph, language warnings, local bodies and `.gitignore` discovery (synthetic data only)."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from corememory import graph_indexer, hub_server
from corememory.file_discovery import GitignoreRules, discover_files
from corememory.graph_indexer import GraphIndexer
from corememory.local_body import _scrub_body, approx_tokens, query_graph_local
from corememory.store import BrainStore
from corememory.sync_client import HybridSyncClient

LIB = """<?php
namespace Demo;

/** Returns a total. */
#[Pure]
function order_total(array $rows): int
{
    return array_sum(array_map('row_price', $rows));
}

if (!function_exists('row_price')) {
    function row_price($row) { return (int) $row['price']; }
}

class OrderRepo extends BaseRepo
{
    public static function make(): self { return new self(); }

    public function find(int $id): array
    {
        $sql = "SELECT o.id FROM orders o
                LEFT JOIN order_lines l ON l.order_id = o.id WHERE o.id = ?";
        return $this->run($sql, $id);
    }

    private function run(string $sql, int $id): array
    {
        $this->db->exec("UPDATE order_stats SET hits = hits + 1");
        return [];
    }
}
"""

PAGE = """<?php
require_once __DIR__ . '/../lib/orders.php';
$repo = OrderRepo::make();
$order = $repo?->find(5);
?>
<h1>Select from the list</h1>
<script>
function openDialog(id) { return id; }
</script>
<?= order_total($order) ?>
"""


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _callers(store: BrainStore, target: str) -> set[str]:
    return {u["qualname"] for u in store.query_graph("demo", target, depth=1)["upstream_impact"]}


def _indexed_files(store: BrainStore) -> set[str]:
    return {
        r["rel_path"]
        for r in store.conn.execute("SELECT rel_path FROM nodes WHERE kind = 'file'").fetchall()
    }


@pytest.fixture
def store(tmp_path: Path):
    with BrainStore(tmp_path / "brain.db") as opened:
        yield opened


@pytest.fixture
def shop(tmp_path: Path) -> Path:
    pytest.importorskip("tree_sitter_php")
    return _write(tmp_path / "shop", {"lib/orders.php": LIB, "web/order.php": PAGE})


# --- 1. PHP support -------------------------------------------------------


def test_php_symbols_calls_and_tables(store: BrainStore, shop: Path) -> None:
    GraphIndexer(store).index_project("demo", shop)

    total = store.query_graph("demo", "order_total", depth=1)
    assert total["matched"][0]["slice"] == "lib/orders.php:L5-L9"
    assert total["matched"][0]["signature"] == "function order_total(array $rows): int"
    # Top-level page code is a caller, with the calling line instead of the whole file
    page_call = next(u for u in total["upstream_impact"] if u["relation"] == "CALLS")
    assert page_call["slice"] == "web/order.php:L10"
    assert "warnings" not in total

    assert _callers(store, "row_price") == {"lib/orders.php::order_total"}
    assert _callers(store, "OrderRepo.run") == {"lib/orders.php::OrderRepo.find"}
    assert "web/order.php" in _callers(store, "OrderRepo.find")
    assert "web/order.php" in _callers(store, "OrderRepo.make")
    assert "web/order.php" in _callers(store, "lib/orders.php")

    tables = {
        d["qualname"]
        for d in store.query_graph("demo", "OrderRepo.find")["downstream_deps"]
        if d["relation"] == "READS_TABLE"
    }
    assert tables == {"table::orders", "table::order_lines"}
    all_tables = {
        r["qualname"] for r in store.conn.execute("SELECT qualname FROM nodes WHERE kind = 'table'")
    }
    assert all_tables == {"table::orders", "table::order_lines", "table::order_stats"}


def test_php_call_prefers_helper_of_same_app(store: BrainStore, tmp_path: Path) -> None:
    pytest.importorskip("tree_sitter_php")
    helper = "<?php function save_row() {}\n"
    root = _write(
        tmp_path / "apps",
        {
            "one/lib/db.php": helper,
            "two/lib/db.php": helper,
            "two/page.php": "<?php include 'lib/db.php'; SAVE_ROW();\n",
            "two/app.js": "function start() { save_row(); }\n",
        },
    )
    GraphIndexer(store).index_project("demo", root)
    assert _callers(store, "two/lib/db.php::save_row") == {"two/page.php"}
    assert _callers(store, "one/lib/db.php::save_row") == set()
    assert _callers(store, "one/lib/db.php") == set()


def test_incremental_index_keeps_callers_of_changed_file(store: BrainStore, shop: Path) -> None:
    indexer = GraphIndexer(store)
    indexer.index_project("demo", shop)
    before = _callers(store, "order_total")
    (shop / "lib/orders.php").write_text(LIB + "\nfunction extra() {}\n", encoding="utf-8")
    result = indexer.index_project("demo", shop)
    assert (result["files_indexed"], result["files_skipped_unchanged"]) == (1, 1)
    assert before == _callers(store, "order_total") == {"web/order.php"}


def test_installing_grammar_reparses_unchanged_php(
    store: BrainStore, shop: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = graph_indexer._load_ts_parser
    monkeypatch.setattr(
        graph_indexer, "_load_ts_parser", lambda lang: None if lang == "php" else real(lang)
    )
    result = GraphIndexer(store).index_project("demo", shop)
    assert result["warnings"][0]["languages"] == {"php": "2 files, definitions only"}
    assert "tree-sitter-php" in store.query_graph("demo", "order_total")["warnings"][0]["message"]

    monkeypatch.setattr(graph_indexer, "_load_ts_parser", real)
    result = GraphIndexer(store).index_project("demo", shop)
    assert result["files_indexed"] == 2
    assert "warnings" not in store.query_graph("demo", "order_total")


def test_same_named_methods_keep_all_calls(store: BrainStore, tmp_path: Path) -> None:
    pytest.importorskip("tree_sitter_javascript")
    source = "function foo() {}\nclass A { render() { foo(); } }\nclass B { render() {} }\n"
    GraphIndexer(store).index_project("demo", _write(tmp_path / "js", {"a.js": source}))
    assert "a.js::render" in _callers(store, "foo")


def test_guards_follow_method_after_grammar_upgrade(
    store: BrainStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("tree_sitter_php")
    source = "<?php\nclass Repo {\nfunction find($id) { return $id; }\n}\n"
    root = _write(tmp_path / "up", {"r.php": source})
    real = graph_indexer._load_ts_parser
    monkeypatch.setattr(
        graph_indexer, "_load_ts_parser", lambda lang: None if lang == "php" else real(lang)
    )
    GraphIndexer(store).index_project("demo", root)
    store.record_security_scan(
        "demo", rel_path="r.php", symbol_name="find", severity="high", status="open",
        guard_rule="Use bound parameters", scanned_commit="abc1234",
    )
    monkeypatch.setattr(graph_indexer, "_load_ts_parser", real)
    GraphIndexer(store).index_project("demo", root)

    assert store.query_graph("demo", "Repo.find")["governance_and_security"]
    findings = store.delta_security_targets("demo")["open_findings"]
    assert [f["qualname"] for f in findings] == ["r.php::Repo.find"]


def test_php_signatures_never_contain_body(store: BrainStore, tmp_path: Path) -> None:
    pytest.importorskip("tree_sitter_php")
    source = (
        "<?php function db() { $db_sifre = 'synthetic-one'; }\n?>\n"
        "<script>\nfunction go(a) { var k = 'synthetic-two'; }\n</script>\n"
    )
    GraphIndexer(store).index_project("demo", _write(tmp_path / "sig", {"a.php": source}))
    export = HybridSyncClient("http://127.0.0.1:9", "synthetic-token").export_project_skeleton(store, "demo")
    assert "function db()" in json.dumps(export) and "function go(a)" in json.dumps(export)
    assert "synthetic-" not in json.dumps(export)


def test_interface_text_is_not_a_table_and_orphans_go(store: BrainStore, tmp_path: Path) -> None:
    pytest.importorskip("tree_sitter_php")
    root = _write(
        tmp_path / "t", {"a.php": "<?php f('From John Smith'); q('SELECT id FROM orders');\n"}
    )
    query = "SELECT qualname FROM nodes WHERE kind = 'table'"
    GraphIndexer(store).index_project("demo", root)
    assert [r["qualname"] for r in store.conn.execute(query)] == ["table::orders"]
    (root / "a.php").write_text("<?php f();\n", encoding="utf-8")
    GraphIndexer(store).index_project("demo", root)
    assert store.conn.execute(query).fetchall() == []


# --- 2. unsupported_language ----------------------------------------------


def test_unsupported_language_warning(store: BrainStore, tmp_path: Path) -> None:
    root = _write(
        tmp_path / "mixed",
        {
            "main.go": "package main\nfunc Serve() { Run() }\nfunc Run() {}\n",
            "ok.py": "def fine():\n    return 1\n",
            "Old.java": "class Old {}\n",
        },
    )
    GraphIndexer(store).index_project("demo", root)

    go = store.query_graph("demo", "Run")
    assert go["upstream_impact"] == []
    assert go["warnings"][0]["code"] == "unsupported_language"
    assert go["warnings"][0]["languages"] == {"go": "1 files, definitions only"}
    assert "warnings" not in store.query_graph("demo", "fine")

    missing = store.query_graph("demo", "NoSuchSymbol")
    assert missing["matched"] == []
    assert missing["warnings"][0]["languages"] == {
        "go": "1 files, definitions only",
        "java": "1 files, not indexed",
    }


def test_warns_when_callers_may_be_in_components(store: BrainStore, tmp_path: Path) -> None:
    root = _write(tmp_path / "v", {"u.js": "function fmt() {}\n", "P.vue": "<script>fmt()</script>"})
    GraphIndexer(store).index_project("demo", root)
    assert "vue" in store.query_graph("demo", "fmt")["warnings"][0]["languages"]


def test_inline_javascript_is_found_with_warning(store: BrainStore, shop: Path) -> None:
    GraphIndexer(store).index_project("demo", shop)
    found = store.query_graph("demo", "openDialog")
    assert found["matched"][0]["slice"] == "web/order.php:L8-L8"
    assert "inline-javascript" in found["warnings"][0]["languages"]


# --- 3. include_body + max_tokens (local only) -----------------------------


def test_body_is_opt_in_and_respects_budget(store: BrainStore, shop: Path) -> None:
    GraphIndexer(store).index_project("demo", shop)
    assert "local_body" not in json.dumps(query_graph_local(store, "demo", "order_total"))

    body = query_graph_local(store, "demo", "order_total", include_body=True)["matched"][0]["local_body"]
    assert body["text"].startswith("#[Pure]\nfunction order_total")
    assert body["text"].endswith("}")
    assert body["truncated"] is False

    long_body = "\n".join(f"    $a{i} = {i};" for i in range(400))
    (shop / "lib/long.php").write_text(f"<?php\nfunction long_one() {{\n{long_body}\n}}\n", encoding="utf-8")
    GraphIndexer(store).index_project("demo", shop)
    cut = query_graph_local(store, "demo", "long_one", include_body=True, max_tokens=100)
    cut_body = cut["matched"][0]["local_body"]
    assert cut_body["truncated"] is True
    assert approx_tokens(cut_body["text"]) <= 100


def test_body_follows_file_changes(store: BrainStore, shop: Path) -> None:
    GraphIndexer(store).index_project("demo", shop)
    path = shop / "lib/orders.php"
    path.write_text(LIB.replace("<?php\n", "<?php\n\n\n\n", 1), encoding="utf-8")
    moved = query_graph_local(store, "demo", "order_total", include_body=True)["matched"][0]["local_body"]
    assert moved["stale_index"] is True
    assert moved["start_line"] == 8
    assert "function order_total" in moved["text"]

    path.write_text("<?php\n", encoding="utf-8")
    gone = query_graph_local(store, "demo", "order_total", include_body=True)["matched"][0]["local_body"]
    assert gone["error"] == "stale_index"


def test_body_redacts_literal_secrets(store: BrainStore, tmp_path: Path) -> None:
    pytest.importorskip("tree_sitter_php")
    source = """<?php
function connect() {
    $db_sifre = 'synthetic-one';
    define('APP_HMAC_KEY', "synthetic-two");
    return ['password' => 'synthetic-three', 'name' => 'visible'];
}
"""
    GraphIndexer(store).index_project("demo", _write(tmp_path / "s", {"c.php": source}))
    body = query_graph_local(store, "demo", "connect", include_body=True)["matched"][0]["local_body"]
    assert "synthetic-" not in body["text"]
    assert "visible" in body["text"]
    assert body["redactions"] == 3


@pytest.mark.parametrize(
    "line",
    [
        "$db = new PDO($dsn, 'user', 'SYNTH');",
        "$c = mysqli_connect('h', 'u', 'SYNTH', 'name');",
        "$h = hash_hmac('sha256', $data, 'SYNTH');",
        "$pass = getenv('X') ?: 'SYNTH';",
        "$api_key = $_ENV['X'] ?? 'SYNTH';",
        "if ($_POST['sifre'] === 'SYNTH') {}",
        "$parola = 'ab\\'SYNTH';",
        "$token = 'line\nSYNTH';",
        "$secret = <<<EOT\nSYNTH\nEOT;",
        "curl_setopt($c, CURLOPT_USERPWD, 'u:SYNTH');",
        "$h = ['Authorization: Basic U1lOVEhTWU5USA=='];",
        "$q = \"CREATE USER a IDENTIFIED BY 'SYNTH'\";",
    ],
)
def test_common_php_secret_forms_are_redacted(line: str) -> None:
    clean, count = _scrub_body(line)
    assert count >= 1
    assert "SYNTH" not in clean and "U1lOVEh" not in clean


def test_scrubbing_long_runs_is_fast() -> None:
    started = time.perf_counter()
    _scrub_body("$x = '" + "aB3_" * 75_000 + "';")
    assert time.perf_counter() - started < 5


def test_body_never_reaches_database_outbox_or_hub(
    store: BrainStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("tree_sitter_php")
    marker = "BODY_MARKER_STAYS_LOCAL"
    root = _write(tmp_path / "p", {"a.php": f"<?php\nfunction f_one() {{\n  echo '{marker}';\n}}\n"})
    GraphIndexer(store).index_project("demo", root)
    result = query_graph_local(store, "demo", "f_one", include_body=True)
    assert marker in json.dumps(result)

    # Even a payload that carries a query result loses the body at the sync gate
    store._enqueue_outbox("k", "demo", "handoff", {"graph": result})
    store.conn.commit()
    assert marker not in "\n".join(store.conn.iterdump())
    assert str(root) not in json.dumps([dict(r) for r in store.conn.execute("SELECT * FROM sync_outbox")])

    sent: list[str] = []

    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def read(self) -> bytes:
            return b"{}"

    def _fake_urlopen(req, timeout):
        sent.append(req.data.decode("utf-8"))
        return _Response()

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)
    HybridSyncClient("http://127.0.0.1:9", "synthetic-token").push_pending(store, project_id="demo")
    assert "f_one" in sent[0]
    assert marker not in sent[0]
    assert "local_root" not in sent[0] and root.name + "/" not in sent[0]

    assert "local_body" not in Path(hub_server.__file__).read_text(encoding="utf-8")


def test_body_needs_local_project_root(store: BrainStore, shop: Path) -> None:
    GraphIndexer(store).index_project("demo", shop)
    store.conn.execute("DELETE FROM schema_meta WHERE key LIKE 'local_root:%'")
    result = query_graph_local(store, "demo", "order_total", include_body=True)
    assert "project_root_unknown" in result["body_error"]
    assert "local_body" not in result["matched"][0]


# --- 4. .gitignore and directory pruning -----------------------------------

TREE = {
    ".gitignore": "/old/\n*.gen.py\n!keep.gen.py\n",
    "app.py": "def a(): pass\n",
    "x.gen.py": "def b(): pass\n",
    "keep.gen.py": "def c(): pass\n",
    "old/copy.py": "def d(): pass\n",
    "sub/.gitignore": "tmp/\n",
    "sub/tmp/t.py": "def e(): pass\n",
    "sub/old/fine.py": "def f(): pass\n",
    "vendor/lib.py": "def g(): pass\n",
    "skipme/deep/h.py": "def h(): pass\n",
}
VISIBLE = {"app.py", "keep.gen.py", "sub/old/fine.py", "skipme/deep/h.py"}


@pytest.mark.parametrize("use_git", [False, True])
def test_gitignore_is_respected(store: BrainStore, tmp_path: Path, use_git: bool) -> None:
    root = _write(tmp_path / "tree", TREE)
    if use_git:
        if shutil.which("git") is None:
            pytest.skip("git is not installed")
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    indexer = GraphIndexer(store)
    indexer.index_project("demo", root)
    assert _indexed_files(store) == VISIBLE

    # A path that becomes ignored later leaves the graph
    (root / ".gitignore").write_text(TREE[".gitignore"] + "skipme\n", encoding="utf-8")
    assert indexer.index_project("demo", root)["files_pruned"] == 1
    assert _indexed_files(store) == VISIBLE - {"skipme/deep/h.py"}


def test_nested_repository_and_ignored_parent(tmp_path: Path) -> None:
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    outer = _write(
        tmp_path / "outer",
        {".gitignore": "hidden/\n", "a.py": "", "hidden/b.py": "", "inner/.gitignore": "no.py\n",
         "inner/c.py": "", "inner/no.py": ""},
    )
    for repo in (outer, outer / "inner"):
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    names = {p.relative_to(outer).as_posix() for p in discover_files(outer, set()) if p.suffix == ".py"}
    assert names == {"a.py", "inner/c.py"}
    # Indexing a folder that the outer repository ignores must not yield an empty project
    assert [p.name for p in discover_files(outer / "hidden", set())] == ["b.py"]


def test_ignore_option_accepts_names_and_paths(tmp_path: Path) -> None:
    root = _write(tmp_path / "r", {"a/x/1.py": "", "b/x/2.py": "", "c/3.py": ""})
    names = {p.name for p in discover_files(root, {"a/x", "c"})}
    assert names == {"2.py"}


@pytest.mark.parametrize(
    ("pattern", "path", "is_dir", "expected"),
    [
        ("*.log", "a/b/x.log", False, True),
        ("/x.log", "a/x.log", False, None),
        ("docs/*.md", "docs/a/b.md", False, None),
        ("docs/**/b.md", "docs/a/c/b.md", False, True),
        ("**/cache", "a/cache", True, True),
        ("cache/", "cache", False, None),
        ("f[0-9].py", "f7.py", False, True),
        ("\\#x", "#x", False, True),
        ("# comment", "# comment", False, None),
    ],
)
def test_builtin_gitignore_patterns(pattern: str, path: str, is_dir: bool, expected: bool | None) -> None:
    assert GitignoreRules(pattern).verdict(path, is_dir) is expected
