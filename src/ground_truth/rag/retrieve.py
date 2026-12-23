"""Hybrid retrieval for Ground Truth RAG.

Combines FTS5 keyword search with sqlite-vec KNN using Reciprocal Rank Fusion.
Degrades to keyword-only when no embedder is provided or the vector index is
unavailable/empty.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import asdict, dataclass
from typing import Any, Optional

from .embed import Embedder
from . import index as _index
from .index import MAPPING_TABLE, VEC_TABLE

# Standard RRF constant.
RRF_K = 60
# How many candidates to pull from each leg before fusion.
CANDIDATE_MULTIPLIER = 4


@dataclass(slots=True)
class RetrievedChunk:
    """A citation-ready retrieval hit."""

    chunk_id: int
    document_id: int
    title: Optional[str]
    path: str
    page: Optional[int]
    section: Optional[str]
    text: str
    score: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class RetrievalResult:
    """Retrieval outcome with explicit mode."""

    mode: str  # "hybrid" | "keyword"
    items: list[RetrievedChunk]
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "items": [item.to_dict() for item in self.items],
            "message": self.message,
        }


_STOPWORDS = frozenset(
    "a an and are as at be but by can could did do does for from had has have i if in "
    "into is it its me my no not of on or our should so than that the their them then "
    "there these they this to was we were what when where which who why will with would "
    "you your".split()
)


def _sanitize_fts_query(query: str) -> str | None:
    """Convert arbitrary user text into a safe FTS5 MATCH query.

    Terms are OR-joined (after dropping stopwords) so a natural-language
    question still finds chunks that match any of its content words; bm25
    ranks chunks matching more of them higher.
    """
    tokens = re.findall(r"[A-Za-z0-9_]+", query, flags=re.UNICODE)
    if not tokens:
        return None
    content = [t for t in tokens if t.lower() not in _STOPWORDS] or tokens
    return " OR ".join(f'"{t}"' for t in content)


def _keyword_candidates(
    conn: sqlite3.Connection, query: str, limit: int
) -> list[dict[str, Any]]:
    match_query = _sanitize_fts_query(query)
    if match_query is None or limit <= 0:
        return []
    sql = """
        SELECT
            c.id AS chunk_id,
            c.document_id AS document_id,
            d.title AS title,
            d.path AS path,
            c.page AS page,
            c.section AS section,
            c.text AS text,
            bm25(chunks_fts) AS bm25_score
        FROM chunks_fts
        JOIN chunks c ON c.id = chunks_fts.rowid
        JOIN documents d ON d.id = c.document_id
        WHERE chunks_fts MATCH ?
        ORDER BY bm25_score ASC, c.id ASC
        LIMIT ?
    """
    rows = conn.execute(sql, (match_query, limit)).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        out.append(
            {
                "chunk_id": int(row["chunk_id"]),
                "document_id": int(row["document_id"]),
                "title": row["title"],
                "path": row["path"],
                "page": row["page"],
                "section": row["section"],
                "text": row["text"],
                "_keyword_rank": len(out),
            }
        )
    return out


def _vector_candidates(
    conn: sqlite3.Connection,
    query: str,
    embedder: Embedder,
    limit: int,
) -> tuple[list[dict[str, Any]], str | None]:
    """Return (candidates, error_message).

    On any vector-path failure returns ([], message) so caller can degrade.
    """
    if limit <= 0:
        return [], None

    available, msg = _index.vec_available(conn)
    if not available:
        return [], f"vector search unavailable: {msg}"
    if not _index._table_exists(conn, VEC_TABLE) or not _index._table_exists(conn, MAPPING_TABLE):
        return [], "vector index not built"

    # Confirm there is at least one embedding.
    count = conn.execute(f"SELECT COUNT(*) AS n FROM {MAPPING_TABLE}").fetchone()
    if count is None or int(count["n"]) == 0:
        return [], "vector index is empty"

    try:
        vectors = embedder.embed([query])
    except Exception as e:
        return [], f"embedding query failed: {e}"
    if not vectors or not vectors[0]:
        return [], "embedder returned empty query vector"
    qvec = vectors[0]

    try:
        import sqlite_vec  # type: ignore

        qblob = sqlite_vec.serialize_float32(list(qvec))
    except Exception as e:
        return [], f"could not serialize query vector: {e}"

    # vec0 KNN query: returns rowid and distance.
    try:
        rows = conn.execute(
            f"""
            SELECT rowid, distance
            FROM {VEC_TABLE}
            WHERE embedding MATCH ?
            ORDER BY distance
            LIMIT ?
            """,
            (qblob, limit),
        ).fetchall()
    except Exception as e:
        return [], f"vector query failed: {e}"

    if not rows:
        return [], None

    # rowid is chunk_id by construction.
    chunk_ids = [int(r["rowid"]) for r in rows]
    distance_by_id = {int(r["rowid"]): float(r["distance"]) for r in rows}
    placeholders = ",".join("?" for _ in chunk_ids)
    detail_rows = conn.execute(
        f"""
        SELECT
            c.id AS chunk_id,
            c.document_id AS document_id,
            d.title AS title,
            d.path AS path,
            c.page AS page,
            c.section AS section,
            c.text AS text
        FROM chunks c
        JOIN documents d ON d.id = c.document_id
        WHERE c.id IN ({placeholders})
        """,
        chunk_ids,
    ).fetchall()
    by_id = {int(r["chunk_id"]): r for r in detail_rows}

    out: list[dict[str, Any]] = []
    for rank, cid in enumerate(chunk_ids):
        row = by_id.get(cid)
        if row is None:
            # Stale vector row pointing at deleted chunk; skip defensively.
            continue
        out.append(
            {
                "chunk_id": int(row["chunk_id"]),
                "document_id": int(row["document_id"]),
                "title": row["title"],
                "path": row["path"],
                "page": row["page"],
                "section": row["section"],
                "text": row["text"],
                "_vector_rank": rank,
                "_distance": distance_by_id.get(cid),
            }
        )
    return out, None


def _rrf_fuse(
    keyword: list[dict[str, Any]],
    vector: list[dict[str, Any]],
    *,
    k: int,
    rrf_k: int = RRF_K,
) -> list[RetrievedChunk]:
    # Merge by chunk_id.
    merged: dict[int, dict[str, Any]] = {}

    def ensure(item: dict[str, Any]) -> dict[str, Any]:
        cid = int(item["chunk_id"])
        if cid not in merged:
            merged[cid] = {
                "chunk_id": cid,
                "document_id": int(item["document_id"]),
                "title": item["title"],
                "path": item["path"],
                "page": item["page"],
                "section": item["section"],
                "text": item["text"],
                "score": 0.0,
            }
        return merged[cid]

    for rank, item in enumerate(keyword):
        entry = ensure(item)
        entry["score"] += 1.0 / (rrf_k + rank + 1)

    for rank, item in enumerate(vector):
        entry = ensure(item)
        entry["score"] += 1.0 / (rrf_k + rank + 1)

    # Sort by fused score desc, then chunk_id asc for stability.
    ordered = sorted(merged.values(), key=lambda x: (-x["score"], x["chunk_id"]))
    return [
        RetrievedChunk(
            chunk_id=item["chunk_id"],
            document_id=item["document_id"],
            title=item["title"],
            path=item["path"],
            page=item["page"],
            section=item["section"],
            text=item["text"],
            score=float(item["score"]),
        )
        for item in ordered[:k]
    ]


def _keyword_only(
    conn: sqlite3.Connection, query: str, *, k: int, message: str = ""
) -> RetrievalResult:
    candidates = _keyword_candidates(conn, query, limit=k)
    items = [
        RetrievedChunk(
            chunk_id=c["chunk_id"],
            document_id=c["document_id"],
            title=c["title"],
            path=c["path"],
            page=c["page"],
            section=c["section"],
            text=c["text"],
            # Normalize keyword-only score into a positive descending value so
            # callers see "higher is better" consistently across modes.
            score=1.0 / (RRF_K + i + 1),
        )
        for i, c in enumerate(candidates)
    ]
    return RetrievalResult(mode="keyword", items=items, message=message)


def retrieve(
    conn: sqlite3.Connection,
    query: str,
    *,
    k: int = 8,
    embedder: Embedder | None = None,
) -> RetrievalResult:
    """Retrieve relevant chunks for ``query``.

    - When ``embedder`` is provided and the vector index is usable, returns
      hybrid FTS5+vector results fused with RRF (``mode='hybrid'``).
    - Otherwise degrades to keyword-only (``mode='keyword'``) with no exception.
    """
    if k <= 0:
        return RetrievalResult(mode="keyword", items=[], message="k <= 0")

    if not query or not query.strip():
        return RetrievalResult(mode="keyword", items=[], message="empty query")

    candidate_limit = max(k * CANDIDATE_MULTIPLIER, k)

    if embedder is None:
        return _keyword_only(
            conn, query, k=k, message="no embedder provided; keyword-only retrieval"
        )

    # Try hybrid. Any vector-side failure degrades cleanly.
    vector_candidates, vec_error = _vector_candidates(
        conn, query, embedder, candidate_limit
    )
    keyword_candidates = _keyword_candidates(conn, query, candidate_limit)

    if vec_error is not None:
        # Degrade to keyword-only but still return keyword hits.
        items = _rrf_fuse(keyword_candidates, [], k=k)
        # _rrf_fuse with empty vector just ranks keyword; but we want mode=keyword.
        # Rebuild as keyword-only for clarity.
        return _keyword_only(
            conn,
            query,
            k=k,
            message=f"degraded to keyword-only ({vec_error})",
        )

    if not vector_candidates and not keyword_candidates:
        return RetrievalResult(mode="hybrid", items=[], message="no matches")

    # If we have no vector candidates but no error (e.g. empty index handled above
    # returns error; this is defensive), still fuse.
    items = _rrf_fuse(keyword_candidates, vector_candidates, k=k)
    mode = "hybrid" if vector_candidates else "keyword"
    message = "" if vector_candidates else "vector index returned no candidates; keyword-only results"
    return RetrievalResult(mode=mode, items=items, message=message)


__all__ = ["RetrievedChunk", "RetrievalResult", "retrieve", "RRF_K"]
