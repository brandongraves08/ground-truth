"""Vector index build/maintenance for Ground Truth RAG.

Embeddings are stored in a sqlite-vec ``vec0`` virtual table and mapped back to
``chunks`` via ``chunk_embeddings``. Build is idempotent: only chunks with no
stored embedding are embedded.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .embed import Embedder

VEC_TABLE = "chunk_vec"
MAPPING_TABLE = "chunk_embeddings"
META_MODEL_KEY = "rag_embedding_model"
META_DIM_KEY = "rag_embedding_dim"
META_BUILT_AT_KEY = "rag_index_built_at"


@dataclass(slots=True)
class IndexBuildResult:
    """Outcome of an index build attempt."""

    status: str  # "ok" | "unavailable" | "error"
    embedded: int
    total_chunks: int
    dim: int | None
    model: str | None
    message: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "embedded": self.embedded,
            "total_chunks": self.total_chunks,
            "dim": self.dim,
            "model": self.model,
            "message": self.message,
        }


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _load_sqlite_vec(conn: sqlite3.Connection) -> tuple[bool, str]:
    """Try to load the sqlite-vec extension. Returns (available, message)."""
    try:
        import sqlite_vec  # type: ignore
    except Exception as e:  # pragma: no cover - exercised via monkeypatch in tests
        return False, f"sqlite-vec Python package not available: {e}"

    try:
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        return True, "sqlite-vec loaded"
    except Exception as e:
        return False, f"sqlite-vec extension could not be loaded: {e}"
    finally:
        try:
            conn.enable_load_extension(False)
        except Exception:
            # Some builds don't support toggling; non-fatal.
            pass


def vec_available(conn: sqlite3.Connection) -> tuple[bool, str]:
    """Return (available, message) for sqlite-vec on this connection."""
    # Fast path: if we've already loaded it in this connection, probe it.
    try:
        conn.execute("SELECT vec_version()").fetchone()
        return True, "sqlite-vec loaded"
    except Exception:
        pass
    return _load_sqlite_vec(conn)


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name = ? LIMIT 1", (name,)
    ).fetchone()
    return row is not None


def _get_meta(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    if row is None:
        return None
    return str(row["value"])


def _set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        """
        INSERT INTO meta(key, value) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (key, value),
    )


def _ensure_mapping_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {MAPPING_TABLE} (
            chunk_id INTEGER PRIMARY KEY REFERENCES chunks(id) ON DELETE CASCADE,
            vec_rowid INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_{MAPPING_TABLE}_vec_rowid ON {MAPPING_TABLE}(vec_rowid)"
    )


def _ensure_vec_table(conn: sqlite3.Connection, dim: int) -> None:
    # vec0 virtual tables do not support IF NOT EXISTS in all builds; check first.
    if _table_exists(conn, VEC_TABLE):
        # Validate dimension matches the recorded dimension if present.
        recorded = _get_meta(conn, META_DIM_KEY)
        if recorded is not None and int(recorded) != dim:
            raise ValueError(
                f"Vector index dimension mismatch: existing dim={recorded}, requested dim={dim}. "
                "Rebuild the index with a consistent embedder."
            )
        return
    conn.execute(
        f"CREATE VIRTUAL TABLE {VEC_TABLE} USING vec0(embedding float[{int(dim)}])"
    )


def ensure_index_schema(conn: sqlite3.Connection, dim: int) -> None:
    """Ensure the vector table and mapping table exist for ``dim``."""
    _ensure_mapping_table(conn)
    _ensure_vec_table(conn, dim)


def index_status(conn: sqlite3.Connection) -> dict[str, Any]:
    """Return a descriptive status of the RAG vector index."""
    available, message = vec_available(conn)
    mapping_exists = _table_exists(conn, MAPPING_TABLE)
    vec_exists = _table_exists(conn, VEC_TABLE)
    total_chunks = int(conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0])
    embedded_chunks = 0
    if mapping_exists:
        embedded_chunks = int(
            conn.execute(f"SELECT COUNT(*) FROM {MAPPING_TABLE}").fetchone()[0]
        )
    return {
        "vec_available": available,
        "vec_message": message,
        "mapping_table": mapping_exists,
        "vec_table": vec_exists,
        "total_chunks": total_chunks,
        "embedded_chunks": embedded_chunks,
        "model": _get_meta(conn, META_MODEL_KEY),
        "dim": (int(_get_meta(conn, META_DIM_KEY)) if _get_meta(conn, META_DIM_KEY) else None),
        "built_at": _get_meta(conn, META_BUILT_AT_KEY),
    }


def _serialize_f32(vector: list[float]) -> bytes:
    import sqlite_vec  # type: ignore

    return sqlite_vec.serialize_float32(vector)


def _pending_chunks(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    if not _table_exists(conn, MAPPING_TABLE):
        # No mapping table yet: everything is pending.
        return conn.execute(
            "SELECT id, text FROM chunks ORDER BY id"
        ).fetchall()
    return conn.execute(
        f"""
        SELECT c.id, c.text
        FROM chunks c
        LEFT JOIN {MAPPING_TABLE} m ON m.chunk_id = c.id
        WHERE m.chunk_id IS NULL
        ORDER BY c.id
        """
    ).fetchall()


def build_index(
    conn: sqlite3.Connection,
    embedder: Embedder,
    *,
    batch_size: int = 64,
) -> IndexBuildResult:
    """Embed chunks that have no embedding yet. Idempotent.

    Returns an :class:`IndexBuildResult`. When sqlite-vec is unavailable, returns
    a result with status ``"unavailable"`` and a clear message (never a silent
    no-op).
    """
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")

    total_chunks = int(conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0])
    model_name = getattr(embedder, "name", embedder.__class__.__name__)

    available, message = vec_available(conn)
    if not available:
        return IndexBuildResult(
            status="unavailable",
            embedded=0,
            total_chunks=total_chunks,
            dim=getattr(embedder, "dim", None),
            model=model_name,
            message=(
                "Vector index unavailable: sqlite-vec is not loaded. "
                f"({message}) Keyword-only retrieval still works; "
                "install/load sqlite-vec to enable hybrid search."
            ),
        )

    pending = _pending_chunks(conn)
    if not pending:
        # Nothing to do, but make sure meta reflects reality if schema exists.
        dim = _get_meta(conn, META_DIM_KEY)
        dim_int = int(dim) if dim else getattr(embedder, "dim", None)
        if dim_int is not None:
            ensure_index_schema(conn, dim_int)
            with conn:
                _set_meta(conn, META_MODEL_KEY, model_name)
                _set_meta(conn, META_DIM_KEY, str(dim_int))
                # Don't bump built_at on a no-op; but if missing, set it.
                if _get_meta(conn, META_BUILT_AT_KEY) is None:
                    _set_meta(conn, META_BUILT_AT_KEY, _utc_now_iso())
        return IndexBuildResult(
            status="ok",
            embedded=0,
            total_chunks=total_chunks,
            dim=dim_int,
            model=model_name,
            message="Index up to date (no new chunks).",
        )

    # Determine dimension. Prefer embedder.dim, else probe.
    dim = getattr(embedder, "dim", None)
    if dim is None:
        probe = embedder.embed([pending[0]["text"]])
        if not probe or not probe[0]:
            raise ValueError("Embedder returned an empty vector for probe input")
        dim = len(probe[0])
        # We consumed the probe; embed this chunk as part of normal batching below
        # by leaving pending as-is (we'll re-embed it; cheap and keeps code simple).
        # Actually avoid double work: handle first batch specially.
        # Simpler: just keep dim and continue; probe cost is tiny.
    dim = int(dim)
    if dim <= 0:
        raise ValueError("Embedding dimension must be positive")

    ensure_index_schema(conn, dim)

    embedded = 0
    # Process in batches.
    for i in range(0, len(pending), batch_size):
        batch = pending[i : i + batch_size]
        texts = [row["text"] for row in batch]
        vectors = embedder.embed(texts)
        if len(vectors) != len(batch):
            raise ValueError(
                f"Embedder returned {len(vectors)} vectors for {len(batch)} texts"
            )
        with conn:
            for row, vec in zip(batch, vectors):
                if len(vec) != dim:
                    raise ValueError(
                        f"Embedder returned vector dim {len(vec)}, expected {dim}"
                    )
                chunk_id = int(row["id"])
                # Use chunk_id as the vec0 rowid for stable mapping.
                blob = _serialize_f32(list(vec))
                # Insert or replace in vec table.
                conn.execute(
                    f"DELETE FROM {VEC_TABLE} WHERE rowid = ?",
                    (chunk_id,),
                )
                conn.execute(
                    f"INSERT INTO {VEC_TABLE}(rowid, embedding) VALUES (?, ?)",
                    (chunk_id, blob),
                )
                conn.execute(
                    f"""
                    INSERT INTO {MAPPING_TABLE}(chunk_id, vec_rowid) VALUES (?, ?)
                    ON CONFLICT(chunk_id) DO UPDATE SET vec_rowid = excluded.vec_rowid
                    """,
                    (chunk_id, chunk_id),
                )
                embedded += 1

    with conn:
        _set_meta(conn, META_MODEL_KEY, model_name)
        _set_meta(conn, META_DIM_KEY, str(dim))
        _set_meta(conn, META_BUILT_AT_KEY, _utc_now_iso())

    return IndexBuildResult(
        status="ok",
        embedded=embedded,
        total_chunks=total_chunks,
        dim=dim,
        model=model_name,
        message=f"Embedded {embedded} new chunk(s).",
    )


__all__ = [
    "IndexBuildResult",
    "build_index",
    "ensure_index_schema",
    "index_status",
    "vec_available",
    "VEC_TABLE",
    "MAPPING_TABLE",
    "META_MODEL_KEY",
    "META_DIM_KEY",
    "META_BUILT_AT_KEY",
]
