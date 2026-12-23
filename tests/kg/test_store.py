from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.db import connect, init_schema
from ground_truth.kg import Entity, get_entity, neighbors, query_entity, upsert_edge, upsert_entity
from ground_truth.library import ingest_file


def _db(tmp_path: Path) -> sqlite3.Connection:
    conn = connect(tmp_path / "library.db")
    init_schema(conn)
    return conn


def _seed_doc(conn: sqlite3.Connection, tmp_path: Path) -> tuple[int, int]:
    p = tmp_path / "guide.md"
    p.write_text(
        "# Water\n\nStore water in a clean container.\n\n## Purification\n\nBoil water to purify it.\n",
        encoding="utf-8",
    )
    doc_id = ingest_file(conn, p, title="Guide")
    chunk_id = int(
        conn.execute(
            "SELECT id FROM chunks WHERE document_id = ? ORDER BY ordinal LIMIT 1",
            (doc_id,),
        ).fetchone()["id"]
    )
    return doc_id, chunk_id


def test_upsert_entity_records_provenance_and_dedupes(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    doc_id, chunk_id = _seed_doc(conn, tmp_path)

    id1 = upsert_entity(
        conn,
        Entity(name="Water", type="Material"),
        document_id=doc_id,
        page=1,
        chunk_id=chunk_id,
    )
    id2 = upsert_entity(
        conn,
        Entity(name=" water ", type="Material"),
        document_id=doc_id,
        page=2,
        chunk_id=chunk_id,
    )

    assert id1 == id2
    row = get_entity(conn, id1)
    assert row is not None
    assert row["name"] == "water"
    assert row["type"] == "Material"
    assert row["document_id"] == doc_id
    assert row["page"] == 1  # first provenance wins
    assert row["chunk_id"] == chunk_id

    rows = conn.execute("SELECT * FROM kg_entities").fetchall()
    assert len(rows) == 1
    conn.close()


def test_upsert_entity_requires_name_and_type(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    doc_id, chunk_id = _seed_doc(conn, tmp_path)

    with pytest.raises(ValueError):
        upsert_entity(conn, Entity(name=" ", type="Material"), document_id=doc_id, page=None, chunk_id=chunk_id)
    with pytest.raises(ValueError):
        upsert_entity(conn, Entity(name="water", type=""), document_id=doc_id, page=None, chunk_id=chunk_id)
    conn.close()


def test_query_entity_by_name_and_type(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    doc_id, chunk_id = _seed_doc(conn, tmp_path)
    upsert_entity(conn, Entity(name="water", type="Material"), document_id=doc_id, page=None, chunk_id=chunk_id)
    upsert_entity(conn, Entity(name="water", type="Hazard"), document_id=doc_id, page=None, chunk_id=chunk_id)

    all_water = query_entity(conn, "Water")
    assert {r["type"] for r in all_water} == {"Material", "Hazard"}
    only_material = query_entity(conn, "WATER", type="Material")
    assert len(only_material) == 1
    assert only_material[0]["type"] == "Material"
    conn.close()


def test_upsert_edge_requires_existing_endpoints_and_records_provenance(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    doc_id, chunk_id = _seed_doc(conn, tmp_path)
    src = upsert_entity(conn, Entity(name="filter", type="Tool"), document_id=doc_id, page=3, chunk_id=chunk_id)
    dst = upsert_entity(conn, Entity(name="water", type="Material"), document_id=doc_id, page=3, chunk_id=chunk_id)

    edge_id = upsert_edge(
        conn,
        src_id=src,
        dst_id=dst,
        relation="purifies",
        document_id=doc_id,
        page=3,
        chunk_id=chunk_id,
    )
    # same provenance+relation dedupes
    edge_id2 = upsert_edge(
        conn,
        src_id=src,
        dst_id=dst,
        relation="purifies",
        document_id=doc_id,
        page=3,
        chunk_id=chunk_id,
    )
    assert edge_id == edge_id2

    row = conn.execute("SELECT * FROM kg_edges WHERE id = ?", (edge_id,)).fetchone()
    assert row is not None
    assert row["src_id"] == src
    assert row["dst_id"] == dst
    assert row["relation"] == "purifies"
    assert row["document_id"] == doc_id
    assert row["page"] == 3
    assert row["chunk_id"] == chunk_id
    conn.close()


def test_upsert_edge_rejects_missing_endpoint(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    doc_id, chunk_id = _seed_doc(conn, tmp_path)
    src = upsert_entity(conn, Entity(name="filter", type="Tool"), document_id=doc_id, page=None, chunk_id=chunk_id)

    with pytest.raises(ValueError, match="entity id does not exist"):
        upsert_edge(
            conn,
            src_id=src,
            dst_id=9999,
            relation="purifies",
            document_id=doc_id,
            page=None,
            chunk_id=chunk_id,
        )
    conn.close()


def test_neighbors_returns_in_and_out_edges(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    doc_id, chunk_id = _seed_doc(conn, tmp_path)
    water = upsert_entity(conn, Entity(name="water", type="Material"), document_id=doc_id, page=None, chunk_id=chunk_id)
    filter_ = upsert_entity(conn, Entity(name="filter", type="Tool"), document_id=doc_id, page=None, chunk_id=chunk_id)
    shelter = upsert_entity(conn, Entity(name="shelter", type="Place"), document_id=doc_id, page=None, chunk_id=chunk_id)

    upsert_edge(conn, src_id=filter_, dst_id=water, relation="purifies", document_id=doc_id, page=1, chunk_id=chunk_id)
    upsert_edge(conn, src_id=shelter, dst_id=water, relation="stores", document_id=doc_id, page=2, chunk_id=chunk_id)

    n = neighbors(conn, water)
    assert len(n) == 2
    directions = {(r["direction"], r["relation"], r["src_name"]) for r in n}
    assert ("in", "purifies", "filter") in directions
    assert ("in", "stores", "shelter") in directions
    # provenance present on neighbor rows
    assert all(r["document_id"] == doc_id for r in n)
    assert all(r["chunk_id"] == chunk_id for r in n)

    assert neighbors(conn, 999999) == []
    conn.close()
