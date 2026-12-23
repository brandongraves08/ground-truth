"""Deterministic KG build from ingested chunks.

The build walks chunks in stable order (document path, chunk ordinal), runs an
extractor, and writes entities/edges with full source provenance. Rebuild is
deterministic for the same source set + extractor name/version: it clears the
existing graph and records build metadata in ``meta``.

This module intentionally does not merge KG rows across different source-set
hashes silently. The source-set hash is recorded; a caller that wants to keep
multiple generations must do so explicitly outside this API.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Optional

from .extract import Entity, Extractor, Relation
from .store import clear_kg, upsert_edge, upsert_entity

META_KG_EXTRACTOR_NAME = "kg_extractor_name"
META_KG_EXTRACTOR_VERSION = "kg_extractor_version"
META_KG_BUILT_AT = "kg_built_at"
META_KG_SOURCE_HASH = "kg_source_hash"
META_KG_DOCUMENT_COUNT = "kg_document_count"
META_KG_CHUNK_COUNT = "kg_chunk_count"
META_KG_ENTITY_COUNT = "kg_entity_count"
META_KG_EDGE_COUNT = "kg_edge_count"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        """
        INSERT INTO meta(key, value) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (key, value),
    )


def _source_set_hash(conn: sqlite3.Connection) -> str:
    """Hash the canonical source identity + text.

    The hash covers document path/sha256 and chunk text/ordering/provenance so
    a rebuild can detect when the source set changed.
    """
    rows = conn.execute(
        """
        SELECT d.path, d.sha256, c.ordinal, c.page, c.section, c.text
        FROM chunks c
        JOIN documents d ON d.id = c.document_id
        ORDER BY d.path ASC, c.ordinal ASC, c.id ASC
        """
    ).fetchall()
    h = hashlib.sha256()
    for row in rows:
        payload = {
            "path": row["path"],
            "sha256": row["sha256"],
            "ordinal": row["ordinal"],
            "page": row["page"],
            "section": row["section"],
            "text": row["text"],
        }
        h.update(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()


def build_kg(
    conn: sqlite3.Connection,
    extractor: Extractor,
    *,
    built_at: Optional[str] = None,
) -> dict[str, Any]:
    """Build/rebuild the KG from current chunks.

    Rebuild policy (deterministic): existing KG rows are cleared, then the
    graph is rebuilt from chunks in stable order. Meta records the extractor
    identity, build time, source hash, and counts. Calling again with the same
    sources and same extractor version produces the same rows.

    The ``built_at`` argument is injectable for deterministic tests; when
    omitted, the current UTC time is recorded.
    """
    if not hasattr(extractor, "name") or not hasattr(extractor, "version"):
        raise TypeError("extractor must define name and version attributes")

    source_hash = _source_set_hash(conn)
    timestamp = built_at or _utc_now_iso()

    rows = conn.execute(
        """
        SELECT
            c.id AS chunk_id,
            c.document_id AS document_id,
            c.page AS page,
            c.section AS section,
            c.text AS text,
            c.ordinal AS ordinal,
            d.path AS path
        FROM chunks c
        JOIN documents d ON d.id = c.document_id
        ORDER BY d.path ASC, c.ordinal ASC, c.id ASC
        """
    ).fetchall()

    with conn:
        clear_kg(conn)

        entity_count = 0
        edge_count = 0
        seen_docs: set[int] = set()

        for row in rows:
            seen_docs.add(int(row["document_id"]))
            items = extractor.extract(row["text"] or "")
            if not items:
                continue

            # Resolve names within this chunk first so relation endpoints can
            # find entities emitted by the same extraction pass.
            name_to_ids: dict[str, list[int]] = {}
            name_type_to_id: dict[tuple[str, str], int] = {}

            # Entities first.
            for item in items:
                if not isinstance(item, Entity):
                    continue
                eid = upsert_entity(
                    conn,
                    item,
                    document_id=int(row["document_id"]),
                    page=row["page"],
                    chunk_id=int(row["chunk_id"]),
                )
                name = " ".join(item.name.strip().lower().split())
                etype = " ".join(item.type.strip().split())
                name_type_to_id[(name, etype)] = eid
                name_to_ids.setdefault(name, [])
                if eid not in name_to_ids[name]:
                    name_to_ids[name].append(eid)

            # Count only unique entity rows after upsert pass.
            # (entity_count is computed from DB after build for accuracy.)

            # Relations second.
            for item in items:
                if not isinstance(item, Relation):
                    continue
                src = " ".join(item.src_name.strip().lower().split())
                dst = " ".join(item.dst_name.strip().lower().split())
                src_ids = name_to_ids.get(src, [])
                dst_ids = name_to_ids.get(dst, [])
                if len(src_ids) != 1 or len(dst_ids) != 1:
                    # Ambiguous or missing endpoint: do not guess.
                    continue
                upsert_edge(
                    conn,
                    src_id=src_ids[0],
                    dst_id=dst_ids[0],
                    relation=item.relation,
                    document_id=int(row["document_id"]),
                    page=row["page"],
                    chunk_id=int(row["chunk_id"]),
                )

        entity_count = int(conn.execute("SELECT COUNT(*) AS n FROM kg_entities").fetchone()["n"])
        edge_count = int(conn.execute("SELECT COUNT(*) AS n FROM kg_edges").fetchone()["n"])

        _set_meta(conn, META_KG_EXTRACTOR_NAME, str(extractor.name))
        _set_meta(conn, META_KG_EXTRACTOR_VERSION, str(extractor.version))
        _set_meta(conn, META_KG_BUILT_AT, timestamp)
        _set_meta(conn, META_KG_SOURCE_HASH, source_hash)
        _set_meta(conn, META_KG_DOCUMENT_COUNT, str(len(seen_docs)))
        _set_meta(conn, META_KG_CHUNK_COUNT, str(len(rows)))
        _set_meta(conn, META_KG_ENTITY_COUNT, str(entity_count))
        _set_meta(conn, META_KG_EDGE_COUNT, str(edge_count))

    return {
        "extractor_name": str(extractor.name),
        "extractor_version": str(extractor.version),
        "built_at": timestamp,
        "source_hash": source_hash,
        "documents": len(seen_docs),
        "chunks": len(rows),
        "entities": entity_count,
        "edges": edge_count,
    }


__all__ = [
    "build_kg",
    "META_KG_EXTRACTOR_NAME",
    "META_KG_EXTRACTOR_VERSION",
    "META_KG_BUILT_AT",
    "META_KG_SOURCE_HASH",
    "META_KG_DOCUMENT_COUNT",
    "META_KG_CHUNK_COUNT",
    "META_KG_ENTITY_COUNT",
    "META_KG_EDGE_COUNT",
]
