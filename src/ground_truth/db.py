"""SQLite schema and connection helpers for Ground Truth.

Schema is versioned via the ``meta`` table (``schema_version`` row).
``init_schema`` is idempotent and safe to call on every connection.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1"

_SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    path TEXT UNIQUE NOT NULL,
    sha256 TEXT NOT NULL,
    title TEXT,
    source_url TEXT,
    license TEXT,
    added_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_documents_sha256 ON documents(sha256);

CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL,
    page INTEGER,
    section TEXT,
    text TEXT NOT NULL,
    start_offset INTEGER,
    end_offset INTEGER
);

CREATE INDEX IF NOT EXISTS idx_chunks_document_id ON chunks(document_id);

-- FTS5 external-content index over chunks(text). content_rowid points at
-- chunks.id so we can join back for citations.
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    text,
    content='chunks',
    content_rowid='id'
);

-- Keep the FTS index in sync with the chunks table.
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
    INSERT INTO chunks_fts(rowid, text) VALUES (new.id, new.text);
END;

CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, text)
        VALUES ('delete', old.id, old.text);
END;

CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, text)
        VALUES ('delete', old.id, old.text);
    INSERT INTO chunks_fts(rowid, text) VALUES (new.id, new.text);
END;

CREATE TABLE IF NOT EXISTS kg_entities (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    type TEXT,
    document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,
    page INTEGER,
    chunk_id INTEGER REFERENCES chunks(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_kg_entities_document_id ON kg_entities(document_id);
CREATE INDEX IF NOT EXISTS idx_kg_entities_name ON kg_entities(name);

CREATE TABLE IF NOT EXISTS kg_edges (
    id INTEGER PRIMARY KEY,
    src_id INTEGER NOT NULL REFERENCES kg_entities(id) ON DELETE CASCADE,
    dst_id INTEGER NOT NULL REFERENCES kg_entities(id) ON DELETE CASCADE,
    relation TEXT NOT NULL,
    document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,
    page INTEGER,
    chunk_id INTEGER REFERENCES chunks(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_kg_edges_src_id ON kg_edges(src_id);
CREATE INDEX IF NOT EXISTS idx_kg_edges_dst_id ON kg_edges(dst_id);
CREATE INDEX IF NOT EXISTS idx_kg_edges_document_id ON kg_edges(document_id);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    """Open a SQLite connection configured for Ground Truth.

    - WAL journal mode for concurrent readers.
    - foreign_keys enforced.
    - row_factory returns sqlite3.Row for dict-like access.
    """
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    """Create/upgrade the schema. Idempotent."""
    conn.executescript(_SCHEMA_SQL)
    # Record schema version (insert if missing, leave existing value alone so
    # future migrations can detect the on-disk version).
    conn.execute(
        "INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)",
        (SCHEMA_VERSION,),
    )
    conn.commit()


def get_meta(conn: sqlite3.Connection, key: str) -> str | None:
    """Return a meta value or None."""
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return None if row is None else str(row["value"])


def schema_version(conn: sqlite3.Connection) -> str | None:
    """Return the recorded schema version."""
    return get_meta(conn, "schema_version")


__all__ = ["SCHEMA_VERSION", "connect", "init_schema", "get_meta", "schema_version"]
