from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.db import connect, init_schema
from ground_truth.library import ingest_file
from ground_truth.rag.embed import DeterministicTestEmbedder
from ground_truth.rag.index import (
    MAPPING_TABLE,
    VEC_TABLE,
    build_index,
    index_status,
    vec_available,
)


def _db(tmp_path: Path) -> sqlite3.Connection:
    conn = connect(tmp_path / "library.db")
    init_schema(conn)
    return conn


def _seed_doc(conn: sqlite3.Connection, tmp_path: Path, name: str, text: str, title: str | None = None) -> int:
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return ingest_file(conn, p, title=title or name)


def test_deterministic_embedder_stable_and_normalized() -> None:
    emb = DeterministicTestEmbedder(dim=16)
    a = emb.embed(["hello world"])[0]
    b = emb.embed(["hello world"])[0]
    c = emb.embed(["different text"])[0]
    assert a == b
    assert a != c
    assert len(a) == 16
    # L2 normalized (approx 1.0)
    norm = sum(x * x for x in a) ** 0.5
    assert abs(norm - 1.0) < 1e-6


def test_build_index_embeds_chunks_and_is_idempotent(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    _seed_doc(conn, tmp_path, "a.txt", "Water storage basics. Keep water clean and cool.")
    _seed_doc(conn, tmp_path, "b.txt", "Food storage basics. Rotate canned goods.")

    total_chunks = int(conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0])
    assert total_chunks > 0

    emb = DeterministicTestEmbedder(dim=16)
    available, msg = vec_available(conn)
    assert available, msg

    r1 = build_index(conn, emb)
    assert r1.status == "ok"
    assert r1.embedded == total_chunks
    assert r1.total_chunks == total_chunks
    assert r1.dim == 16
    assert r1.model == "deterministic-test"

    # Mapping rows == chunks
    mapped = int(conn.execute(f"SELECT COUNT(*) FROM {MAPPING_TABLE}").fetchone()[0])
    assert mapped == total_chunks

    # Second call embeds nothing new.
    r2 = build_index(conn, emb)
    assert r2.status == "ok"
    assert r2.embedded == 0
    assert r2.total_chunks == total_chunks

    mapped2 = int(conn.execute(f"SELECT COUNT(*) FROM {MAPPING_TABLE}").fetchone()[0])
    assert mapped2 == total_chunks

    # Meta recorded.
    model = conn.execute("SELECT value FROM meta WHERE key='rag_embedding_model'").fetchone()["value"]
    dim = conn.execute("SELECT value FROM meta WHERE key='rag_embedding_dim'").fetchone()["value"]
    built_at = conn.execute("SELECT value FROM meta WHERE key='rag_index_built_at'").fetchone()["value"]
    assert model == "deterministic-test"
    assert dim == "16"
    assert built_at is not None and "T" in built_at

    status = index_status(conn)
    assert status["embedded_chunks"] == total_chunks
    assert status["total_chunks"] == total_chunks
    assert status["vec_available"] is True
    conn.close()


def test_build_index_only_embeds_new_chunks(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    _seed_doc(conn, tmp_path, "a.txt", "Water storage basics.")
    emb = DeterministicTestEmbedder(dim=16)

    r1 = build_index(conn, emb)
    assert r1.embedded > 0
    first_embedded = r1.embedded

    # Add a new document after initial build.
    _seed_doc(conn, tmp_path, "b.txt", "Radio communication plan for emergencies.")
    total_after = int(conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0])
    assert total_after > first_embedded

    r2 = build_index(conn, emb)
    assert r2.status == "ok"
    assert r2.embedded == total_after - first_embedded
    assert r2.total_chunks == total_after

    mapped = int(conn.execute(f"SELECT COUNT(*) FROM {MAPPING_TABLE}").fetchone()[0])
    assert mapped == total_after
    conn.close()


def test_build_index_empty_library(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    emb = DeterministicTestEmbedder(dim=16)
    r = build_index(conn, emb)
    assert r.status == "ok"
    assert r.embedded == 0
    assert r.total_chunks == 0
    conn.close()


def test_build_index_vec_unavailable_returns_clear_status(tmp_path: Path, monkeypatch) -> None:
    conn = _db(tmp_path)
    _seed_doc(conn, tmp_path, "a.txt", "Some content.")

    # Force the loader to report unavailable.
    import ground_truth.rag.index as idx

    monkeypatch.setattr(idx, "_load_sqlite_vec", lambda conn: (False, "no sqlite-vec in test"))
    # Also make vec_available take the fast-path probe fail by using a fresh conn
    # where vec_version() isn't loaded; our monkeypatch covers the load attempt.
    # Ensure probe doesn't see a previously loaded extension on this connection.
    # (This connection never loaded it, so probe will fail and then call our patched loader.)
    emb = DeterministicTestEmbedder(dim=16)
    r = build_index(conn, emb)
    assert r.status == "unavailable"
    assert r.embedded == 0
    assert r.total_chunks == 1
    assert "sqlite-vec" in r.message.lower()
    assert "keyword-only" in r.message.lower()

    # No mapping table rows / no silent partial state.
    assert not idx._table_exists(conn, MAPPING_TABLE)
    conn.close()
