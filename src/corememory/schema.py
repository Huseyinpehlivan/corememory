"""SQLite schema for CoreMemory's 3-pillar Software Brain.

Designed to stay portable to PostgreSQL for the Hermes VPS hybrid sync tier
without requiring Neo4j or external graph daemons.

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import sqlite3

SCHEMA_VERSION = 1

DDL_STATEMENTS = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA synchronous = NORMAL;

CREATE TABLE IF NOT EXISTS schema_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    project_id          TEXT PRIMARY KEY,
    display_name        TEXT NOT NULL,
    repo_url            TEXT NOT NULL DEFAULT '',
    sync_policy         TEXT NOT NULL DEFAULT 'skeleton_and_memory',
    last_indexed_commit TEXT NOT NULL DEFAULT '',
    updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS nodes (
    node_id      TEXT PRIMARY KEY,
    project_id   TEXT NOT NULL,
    kind         TEXT NOT NULL,
    qualname     TEXT NOT NULL,
    rel_path     TEXT NOT NULL DEFAULT '',
    signature    TEXT NOT NULL DEFAULT '',
    start_line   INTEGER NOT NULL DEFAULT 0,
    end_line     INTEGER NOT NULL DEFAULT 0,
    content_hash TEXT NOT NULL DEFAULT '',
    language     TEXT NOT NULL DEFAULT '',
    meta_json    TEXT NOT NULL DEFAULT '{}',
    updated_at   TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_nodes_project_kind
    ON nodes(project_id, kind);
CREATE INDEX IF NOT EXISTS idx_nodes_project_path
    ON nodes(project_id, rel_path);
CREATE INDEX IF NOT EXISTS idx_nodes_project_qualname
    ON nodes(project_id, qualname);

CREATE TABLE IF NOT EXISTS edges (
    edge_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    src_id     TEXT NOT NULL,
    dst_id     TEXT NOT NULL,
    relation   TEXT NOT NULL,
    weight     REAL NOT NULL DEFAULT 1.0,
    meta_json  TEXT NOT NULL DEFAULT '{}',
    UNIQUE(project_id, src_id, dst_id, relation),
    FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_edges_project_src
    ON edges(project_id, src_id);
CREATE INDEX IF NOT EXISTS idx_edges_project_dst
    ON edges(project_id, dst_id);

CREATE TABLE IF NOT EXISTS memory_events (
    event_id             TEXT PRIMARY KEY,
    project_id           TEXT NOT NULL,
    branch               TEXT NOT NULL DEFAULT 'main',
    commit_ref           TEXT NOT NULL DEFAULT '',
    working_tree_hash    TEXT NOT NULL DEFAULT '',
    agent_id             TEXT NOT NULL DEFAULT 'unknown',
    event_type           TEXT NOT NULL,
    title                TEXT NOT NULL,
    summary              TEXT NOT NULL,
    next_step            TEXT NOT NULL DEFAULT '',
    verification_status  TEXT NOT NULL DEFAULT 'not_run',
    verification_cmd     TEXT NOT NULL DEFAULT '',
    supersedes_id        TEXT NOT NULL DEFAULT '',
    superseded_by        TEXT NOT NULL DEFAULT '',
    status               TEXT NOT NULL DEFAULT 'active',
    touched_targets_json TEXT NOT NULL DEFAULT '[]',
    redactions           INTEGER NOT NULL DEFAULT 0,
    created_at           TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_events_project_branch
    ON memory_events(project_id, branch, event_type, status, created_at DESC);

CREATE TABLE IF NOT EXISTS security_scans (
    scan_id              TEXT PRIMARY KEY,
    project_id           TEXT NOT NULL,
    target_node_id       TEXT NOT NULL DEFAULT '',
    rel_path             TEXT NOT NULL,
    symbol_name          TEXT NOT NULL DEFAULT '',
    scanned_commit       TEXT NOT NULL DEFAULT '',
    target_hash          TEXT NOT NULL DEFAULT '',
    scanner              TEXT NOT NULL DEFAULT 'manual',
    severity             TEXT NOT NULL DEFAULT 'info',
    status               TEXT NOT NULL DEFAULT 'guard',
    guard_rule           TEXT NOT NULL DEFAULT '',
    public_note          TEXT NOT NULL DEFAULT '',
    local_exploit_detail TEXT NOT NULL DEFAULT '',
    created_at           TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_security_project_target
    ON security_scans(project_id, rel_path, symbol_name, created_at DESC);

CREATE TABLE IF NOT EXISTS work_leases (
    lease_id     TEXT PRIMARY KEY,
    project_id   TEXT NOT NULL,
    branch       TEXT NOT NULL DEFAULT 'main',
    agent_id     TEXT NOT NULL,
    target_scope TEXT NOT NULL,
    note         TEXT NOT NULL DEFAULT '',
    started_at   TEXT NOT NULL,
    expires_at   TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_leases_project_expires
    ON work_leases(project_id, expires_at);

CREATE TABLE IF NOT EXISTS sync_outbox (
    seq_id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    event_key              TEXT NOT NULL UNIQUE,
    project_id             TEXT NOT NULL,
    payload_type           TEXT NOT NULL,
    sanitized_payload_json TEXT NOT NULL,
    sync_state             TEXT NOT NULL DEFAULT 'pending',
    created_at             TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_outbox_state
    ON sync_outbox(sync_state, seq_id);

CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
    entry_id UNINDEXED,
    project_id UNINDEXED,
    entry_kind UNINDEXED,
    title,
    body,
    tags
);
"""


def init_schema(conn: sqlite3.Connection) -> None:
    """Apply CoreMemory schema migrations idempotently."""
    try:
        row = conn.execute(
            "SELECT value FROM schema_meta WHERE key = 'schema_version'"
        ).fetchone()
        if row is not None and str(row[0]) == str(SCHEMA_VERSION):
            return
    except sqlite3.OperationalError:
        pass
    conn.executescript(DDL_STATEMENTS)
    conn.execute(
        "INSERT OR REPLACE INTO schema_meta(key, value) VALUES ('schema_version', ?)",
        (str(SCHEMA_VERSION),),
    )
    conn.commit()
