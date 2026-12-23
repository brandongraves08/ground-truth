"""FTS5 search over ingested chunks with citation-ready results."""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from .manifest import Citation


_STOPWORDS = frozenset(
    "a an and are as at be but by can could did do does for from had has have i if in "
    "into is it its me my no not of on or our should so than that the their them then "
    "there these they this to was we were what when where which who why will with would "
    "you your".split()
)


def _sanitize_fts_query(query: str) -> str | None:
    """Convert arbitrary user text into a safe FTS5 MATCH query.

    We tokenize to alphanumeric/underscore tokens, drop stopwords and OR the
    rest, so a natural-language question still matches chunks on any of its
    content words (bm25 ranks chunks matching more of them higher). This
    avoids FTS syntax errors from characters like quotes, colons,
    parentheses, or bare operators.

    Returns None when the query contains no searchable tokens.
    """
    tokens = re.findall(r"[A-Za-z0-9_]+", query, flags=re.UNICODE)
    if not tokens:
        return None
    content = [t for t in tokens if t.lower() not in _STOPWORDS] or tokens
    # Quote each token as a literal term and join with OR.
    return " OR ".join(f'"{t}"' for t in content)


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
