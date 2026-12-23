"""Read-only library tools.

Pure reads over the local SQLite DB. Returns structured citation/provenance data
and never mutates state.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from ground_truth.library.search import search


class DocumentNotFound(LookupError):
    """Raised when a requested document id does not exist."""


def search_library(
    conn: sqlite3.Connection,
    query: str,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Search the library and return citation-ready FTS hits."""
    return search(conn, query, limit=limit)


def read_document(conn: sqlite3.Connection, document_id: int) -> dict[str, Any]:
    """Return document metadata plus its chunks.

    Raises DocumentNotFound for a missing id.
    """
    row = conn.execute(
        """
        SELECT id, path, sha256, title, source_url, license, added_at
        FROM documents
        WHERE id = ?
        """,
        (int(document_id),),
    ).fetchone()
    if row is None:
        raise DocumentNotFound(f"document not found: {document_id}")

    chunks = conn.execute(
        """
        SELECT id, ordinal, page, section, text, start_offset, end_offset
        FROM chunks
        WHERE document_id = ?
        ORDER BY ordinal ASC, id ASC
        """,
        (int(document_id),),
    ).fetchall()

    return {
        "document": {
            "id": int(row["id"]),
            "path": row["path"],
            "sha256": row["sha256"],
            "title": row["title"],
            "source_url": row["source_url"],
            "license": row["license"],
            "added_at": row["added_at"],
        },
        "chunks": [
            {
                "id": int(c["id"]),
                "ordinal": int(c["ordinal"]),
                "page": c["page"],
                "section": c["section"],
                "text": c["text"],
                "start_offset": c["start_offset"],
                "end_offset": c["end_offset"],
            }
            for c in chunks
        ],
    }


__all__ = ["DocumentNotFound", "search_library", "read_document"]

from typing import Callable

from .registry import Registry, Tool


def register_library_tools(registry: Registry, conn: sqlite3.Connection) -> None:
    """Register read-only library tools bound to a DB connection."""
    registry.register(
        Tool(
            name="search_library",
            description="Search the local library and return citation-ready FTS hits.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query"},
                    "limit": {
                        "type": "integer",
                        "description": "Max results",
                        "default": 5,
                    },
                },
                "required": ["query"],
            },
            handler=lambda query, limit=5: search_library(conn, query, limit=limit),
            scope="read",
            requires_confirmation=False,
        )
    )
    registry.register(
        Tool(
            name="read_document",
            description="Read a document's metadata and chunks by document id.",
            parameters={
                "type": "object",
                "properties": {
                    "document_id": {
                        "type": "integer",
                        "description": "Document id",
                    }
                },
                "required": ["document_id"],
            },
            handler=lambda document_id: read_document(conn, document_id),
            scope="read",
            requires_confirmation=False,
        )
    )
