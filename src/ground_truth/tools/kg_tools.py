"""KG-facing tool wrappers."""

from __future__ import annotations

import sqlite3
from typing import Any

from ground_truth.kg.store import neighbors, query_entity


def _entity_row_with_provenance(
    conn: sqlite3.Connection, row: dict[str, Any]
) -> dict[str, Any]:
    """Attach source document/chunk provenance to an entity row."""
    out = dict(row)
    doc_id = out.get("document_id")
    chunk_id = out.get("chunk_id")

    doc = None
    if doc_id is not None:
        d = conn.execute(
            "SELECT id, title, path, source_url, license FROM documents WHERE id = ?",
            (int(doc_id),),
        ).fetchone()
        if d is not None:
            doc = {
                "id": int(d["id"]),
                "title": d["title"],
                "path": d["path"],
                "source_url": d["source_url"],
                "license": d["license"],
            }
    out["document"] = doc

    chunk = None
    if chunk_id is not None:
        c = conn.execute(
            "SELECT id, document_id, ordinal, page, section FROM chunks WHERE id = ?",
            (int(chunk_id),),
        ).fetchone()
        if c is not None:
            chunk = {
                "id": int(c["id"]),
                "document_id": int(c["document_id"]),
                "ordinal": int(c["ordinal"]),
                "page": c["page"],
                "section": c["section"],
            }
    out["chunk"] = chunk
    return out


def kg_lookup(conn: sqlite3.Connection, name: str) -> list[dict[str, Any]]:
    """Look up KG entities by name and return provenance-bearing matches.

    Each match includes the entity fields plus:
    - document: {id,title,path,source_url,license} or None
    - chunk: {id,document_id,ordinal,page,section} or None
    - edges: neighbor edges with endpoint names/types and edge provenance
    """
    matches = query_entity(conn, name)
    results: list[dict[str, Any]] = []
    for row in matches:
        item = _entity_row_with_provenance(conn, row)
        item["edges"] = neighbors(conn, int(row["id"]))
        results.append(item)
    return results


__all__ = ["kg_lookup"]


def register_kg_tools(registry, conn: sqlite3.Connection) -> None:
    """Register read-only KG tools bound to a DB connection."""
    from .registry import Tool

    registry.register(
        Tool(
            name="kg_lookup",
            description="Look up KG entities by name with source provenance.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Entity name to look up"},
                },
                "required": ["name"],
            },
            handler=lambda name: kg_lookup(conn, name),
            scope="read",
            requires_confirmation=False,
        )
    )
