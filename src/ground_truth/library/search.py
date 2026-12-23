"""FTS5 search over ingested chunks with citation-ready results."""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from .manifest import Citation


def _sanitize_fts_query(query: str) -> str | None:
    """Convert arbitrary user text into a safe FTS5 MATCH query.

    We tokenize to alphanumeric/underscore tokens and join them as implicit
    AND terms. This avoids FTS syntax errors from characters like quotes,
    colons, parentheses, or bare operators while keeping search useful.

    Returns None when the query contains no searchable tokens.
    """
    tokens = re.findall(r"[A-Za-z0-9_]+", query, flags=re.UNICODE)
    if not tokens:
        return None
    # Quote each token as a literal term. Joining by spaces means AND in FTS5.
    return " ".join(f'"{t}"' for t in tokens)


def search(conn: sqlite3.Connection, query: str, limit: int = 10) -> list[dict[str, Any]]:
    """Search chunks and return citation-ready hit dicts.

    Each hit contains: document_id, title, path, page, section, chunk_id,
    snippet, score.

    Results are ordered by FTS5 bm25 (lower is better; we expose the raw score).
    """
    if limit <= 0:
        return []
    match_query = _sanitize_fts_query(query)
    if match_query is None:
        return []

    sql = """
        SELECT
            d.id AS document_id,
            d.title AS title,
            d.path AS path,
            c.page AS page,
            c.section AS section,
            c.id AS chunk_id,
            snippet(chunks_fts, 0, '<b>', '</b>', '...', 24) AS snippet,
            bm25(chunks_fts) AS score
        FROM chunks_fts
        JOIN chunks c ON c.id = chunks_fts.rowid
        JOIN documents d ON d.id = c.document_id
        WHERE chunks_fts MATCH ?
        ORDER BY score ASC, d.id ASC, c.ordinal ASC
        LIMIT ?
    """
    rows = conn.execute(sql, (match_query, limit)).fetchall()
    results: list[dict[str, Any]] = []
    for row in rows:
        citation = Citation(
            document_id=int(row["document_id"]),
            title=row["title"],
            path=row["path"],
            page=row["page"],
            section=row["section"],
            chunk_id=int(row["chunk_id"]),
        )
        hit = citation.to_dict()
        hit["snippet"] = row["snippet"]
        hit["score"] = float(row["score"])
        results.append(hit)
    return results


__all__ = ["search"]
