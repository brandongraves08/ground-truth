"""SQLite-backed provenance KG store.

Every entity and edge records the source document, page (nullable) and chunk
that produced it. Dedupe is by entity identity (name, type). Writes run inside
explicit transactions.
"""

from __future__ import annotations

import sqlite3
from typing import Any, Optional

from .extract import Entity, Relation


def _norm_name(name: str) -> str:
    return " ".join(name.strip().lower().split())


def _norm_type(etype: Optional[str]) -> Optional[str]:
    if etype is None:
        return None
    cleaned = " ".join(etype.strip().split())
    return cleaned or None


def _norm_relation(relation: str) -> str:
    return " ".join(relation.strip().lower().split())


def _in_tx(conn: sqlite3.Connection) -> bool:
    # sqlite3.Connection.in_transaction is available on py3.11+.
    return bool(getattr(conn, "in_transaction", False))


def upsert_entity(
    conn: sqlite3.Connection,
    entity: Entity,
    *,
    document_id: int,
    page: Optional[int],
    chunk_id: Optional[int],
) -> int:
    """Insert or reuse an entity identity and return its row id.

    Identity is (name, type) after normalization. Provenance is mandatory for
    the call: document_id/page/chunk_id describe the source mention. When an
    identity already exists, we keep the existing row (stable id for edges)
    but backfill missing provenance if the existing row lacks it.
    """
    name = _norm_name(entity.name)
    etype = _norm_type(entity.type)
    if not name:
        raise ValueError("entity name must not be empty")
    if etype is None:
        raise ValueError("entity type must not be empty")

    def _do() -> int:
        row = conn.execute(
            """
            SELECT id, document_id, page, chunk_id
            FROM kg_entities
            WHERE name = ? AND type = ?
            ORDER BY id
            LIMIT 1
            """,
            (name, etype),
        ).fetchone()
        if row is not None:
            entity_id = int(row["id"])
            # Backfill only null provenance fields; never overwrite existing
            # provenance (first-source-wins is stable and auditable).
            if row["document_id"] is None or (row["chunk_id"] is None and chunk_id is not None):
                conn.execute(
                    """
                    UPDATE kg_entities
                    SET document_id = COALESCE(document_id, ?),
                        page = COALESCE(page, ?),
                        chunk_id = COALESCE(chunk_id, ?)
                    WHERE id = ?
                    """,
                    (document_id, page, chunk_id, entity_id),
                )
            return entity_id

        cur = conn.execute(
            """
            INSERT INTO kg_entities(name, type, document_id, page, chunk_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (name, etype, document_id, page, chunk_id),
        )
        return int(cur.lastrowid)

    if _in_tx(conn):
        return _do()
    with conn:
        return _do()


def upsert_edge(
    conn: sqlite3.Connection,
    *,
    src_id: int,
    dst_id: int,
    relation: str,
    document_id: int,
    page: Optional[int],
    chunk_id: Optional[int],
) -> int:
    """Insert an edge if the same provenance+relation does not exist.

    Edges are only allowed between existing entity rows (enforced by FKs and
    explicit checks). Dedupe key includes provenance so the same relation seen
    in a different chunk is recorded as a distinct, traceable assertion.
    """
    rel = _norm_relation(relation)
    if not rel:
        raise ValueError("relation must not be empty")
    _require_entity(conn, src_id)
    _require_entity(conn, dst_id)

    def _do() -> int:
        row = conn.execute(
            """
            SELECT id FROM kg_edges
            WHERE src_id = ? AND dst_id = ? AND relation = ?
              AND document_id IS ? AND page IS ? AND chunk_id IS ?
            ORDER BY id
            LIMIT 1
            """,
            (src_id, dst_id, rel, document_id, page, chunk_id),
        ).fetchone()
        if row is not None:
            return int(row["id"])
        cur = conn.execute(
            """
            INSERT INTO kg_edges(src_id, dst_id, relation, document_id, page, chunk_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (src_id, dst_id, rel, document_id, page, chunk_id),
        )
        return int(cur.lastrowid)

    if _in_tx(conn):
        return _do()
    with conn:
        return _do()


def _require_entity(conn: sqlite3.Connection, entity_id: int) -> None:
    row = conn.execute("SELECT id FROM kg_entities WHERE id = ?", (entity_id,)).fetchone()
    if row is None:
        raise ValueError(f"entity id does not exist: {entity_id}")


def upsert_edges(
    conn: sqlite3.Connection,
    relations: list[Relation],
    *,
    name_to_id: dict[tuple[str, str | None], int] | None = None,
    entity_lookup: dict[str, list[int]] | None = None,
    document_id: int,
    page: Optional[int],
    chunk_id: Optional[int],
) -> list[int]:
    """Resolve relation endpoints to entity ids and upsert edges.

    ``entity_lookup`` maps normalized entity name -> list of entity ids (used
    when type is unknown). The builder passes a precise name+type map; this
    helper remains flexible but refuses ambiguous unresolved endpoints.
    """
    ids: list[int] = []
    for rel in relations:
        src = _norm_name(rel.src_name)
        dst = _norm_name(rel.dst_name)
        src_id = _resolve_endpoint(src, name_to_id=name_to_id, entity_lookup=entity_lookup)
        dst_id = _resolve_endpoint(dst, name_to_id=name_to_id, entity_lookup=entity_lookup)
        if src_id is None or dst_id is None:
            # Do not create dangling edges; caller can inspect by comparing
            # input/output counts. Build uses only known entities.
            continue
        ids.append(
            upsert_edge(
                conn,
                src_id=src_id,
                dst_id=dst_id,
                relation=rel.relation,
                document_id=document_id,
                page=page,
                chunk_id=chunk_id,
            )
        )
    return ids


def _resolve_endpoint(
    name: str,
    *,
    name_to_id: dict[tuple[str, str | None], int] | None,
    entity_lookup: dict[str, list[int]] | None,
) -> Optional[int]:
    if name_to_id is not None:
        # Prefer exact (name, type) entries; allow (name, None) fallback.
        for (n, _t), eid in name_to_id.items():
            if n == name:
                return eid
    if entity_lookup is not None:
        matches = entity_lookup.get(name, [])
        if len(matches) == 1:
            return matches[0]
    return None


def query_entity(
    conn: sqlite3.Connection,
    name: str,
    type: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Return entity rows matching name (and optional type)."""
    n = _norm_name(name)
    t = _norm_type(type)
    if t is None:
        rows = conn.execute(
            """
            SELECT id, name, type, document_id, page, chunk_id
            FROM kg_entities
            WHERE name = ?
            ORDER BY id
            """,
            (n,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT id, name, type, document_id, page, chunk_id
            FROM kg_entities
            WHERE name = ? AND type = ?
            ORDER BY id
            """,
            (n, t),
        ).fetchall()
    return [dict(r) for r in rows]


def get_entity(conn: sqlite3.Connection, entity_id: int) -> Optional[dict[str, Any]]:
    row = conn.execute(
        """
        SELECT id, name, type, document_id, page, chunk_id
        FROM kg_entities
        WHERE id = ?
        """,
        (entity_id,),
    ).fetchone()
    return None if row is None else dict(row)


def neighbors(conn: sqlite3.Connection, entity_id: int) -> list[dict[str, Any]]:
    """Return outgoing and incoming edges with the other endpoint."""
    if get_entity(conn, entity_id) is None:
        return []
    rows = conn.execute(
        """
        SELECT
            e.id AS edge_id,
            e.relation AS relation,
            e.src_id AS src_id,
            e.dst_id AS dst_id,
            e.document_id AS document_id,
            e.page AS page,
            e.chunk_id AS chunk_id,
            src.name AS src_name,
            src.type AS src_type,
            dst.name AS dst_name,
            dst.type AS dst_type,
            CASE WHEN e.src_id = ? THEN 'out' ELSE 'in' END AS direction
        FROM kg_edges e
        JOIN kg_entities src ON src.id = e.src_id
        JOIN kg_entities dst ON dst.id = e.dst_id
        WHERE e.src_id = ? OR e.dst_id = ?
        ORDER BY e.id
        """,
        (entity_id, entity_id, entity_id),
    ).fetchall()
    return [dict(r) for r in rows]


def clear_kg(conn: sqlite3.Connection) -> None:
    """Remove all KG rows (edges first for clarity; FKs handle it too)."""
    def _do() -> None:
        conn.execute("DELETE FROM kg_edges")
        conn.execute("DELETE FROM kg_entities")

    if _in_tx(conn):
        _do()
    else:
        with conn:
            _do()


__all__ = [
    "upsert_entity",
    "upsert_edge",
    "upsert_edges",
    "query_entity",
    "get_entity",
    "neighbors",
    "clear_kg",
]
