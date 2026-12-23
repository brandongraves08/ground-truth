from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.db import connect, init_schema
from ground_truth.kg import DeterministicFakeExtractor, build_kg, neighbors, query_entity
from ground_truth.library import ingest_file


def _db(tmp_path: Path) -> sqlite3.Connection:
    conn = connect(tmp_path / "library.db")
    init_schema(conn)
    return conn


def _seed_library(tmp_path: Path) -> tuple[sqlite3.Connection, int, int]:
    conn = _db(tmp_path)
    a = tmp_path / "water.md"
    a.write_text(
        "# Water\n\nUse a filter to purify water.\n\nStore water in a shelter.\n",
        encoding="utf-8",
    )
    b = tmp_path / "fire.txt"
    b.write_text("A fire can cause smoke. Boil water to reduce contamination.\n", encoding="utf-8")
    id_a = ingest_file(conn, a, title="Water Guide")
    id_b = ingest_file(conn, b, title="Fire Notes")
    return conn, id_a, id_b


def _snapshot(conn: sqlite3.Connection) -> dict[str, list[tuple]]:
    entities = conn.execute(
        "SELECT name, type, document_id, page, chunk_id FROM kg_entities ORDER BY name, type, id"
    ).fetchall()
    edges = conn.execute(
        """
        SELECT s.name, e.relation, d.name, e.document_id, e.page, e.chunk_id
        FROM kg_edges e
        JOIN kg_entities s ON s.id = e.src_id
        JOIN kg_entities d ON d.id = e.dst_id
        ORDER BY s.name, e.relation, d.name, e.document_id, e.page, e.chunk_id, e.id
        """
    ).fetchall()
    return {
        "entities": [tuple(r) for r in entities],
        "edges": [tuple(r) for r in edges],
    }


def test_build_kg_is_deterministic_and_records_meta(tmp_path: Path) -> None:
    conn, _id_a, _id_b = _seed_library(tmp_path)
    extractor = DeterministicFakeExtractor()

    result1 = build_kg(conn, extractor, built_at="2026-12-22T00:00:00+00:00")
    snap1 = _snapshot(conn)

    result2 = build_kg(conn, extractor, built_at="2026-12-22T00:00:00+00:00")
    snap2 = _snapshot(conn)

    assert snap1 == snap2
    assert result1["source_hash"] == result2["source_hash"]
    assert result1["extractor_name"] == "deterministic-fake"
    assert result1["extractor_version"] == "1"
    assert result1["entities"] == len(snap1["entities"])
    assert result1["edges"] == len(snap1["edges"])

    meta = {
        row["key"]: row["value"]
        for row in conn.execute(
            "SELECT key, value FROM meta WHERE key LIKE 'kg_%' ORDER BY key"
        ).fetchall()
    }
    assert meta["kg_extractor_name"] == "deterministic-fake"
    assert meta["kg_extractor_version"] == "1"
    assert meta["kg_built_at"] == "2026-12-22T00:00:00+00:00"
    assert meta["kg_source_hash"] == result1["source_hash"]
    assert int(meta["kg_entity_count"]) == result1["entities"]
    assert int(meta["kg_edge_count"]) == result1["edges"]
    conn.close()


def test_build_kg_provenance_on_every_row(tmp_path: Path) -> None:
    conn, _id_a, _id_b = _seed_library(tmp_path)
    build_kg(conn, DeterministicFakeExtractor(), built_at="2026-12-22T00:00:00+00:00")

    missing_entity_prov = conn.execute(
        """
        SELECT COUNT(*) AS n FROM kg_entities
        WHERE document_id IS NULL OR chunk_id IS NULL
        """
    ).fetchone()["n"]
    missing_edge_prov = conn.execute(
        """
        SELECT COUNT(*) AS n FROM kg_edges
        WHERE document_id IS NULL OR chunk_id IS NULL
        """
    ).fetchone()["n"]
    assert missing_entity_prov == 0
    assert missing_edge_prov == 0

    # Provenance points at real rows.
    orphan_entities = conn.execute(
        """
        SELECT COUNT(*) AS n FROM kg_entities e
        LEFT JOIN documents d ON d.id = e.document_id
        LEFT JOIN chunks c ON c.id = e.chunk_id
        WHERE d.id IS NULL OR c.id IS NULL
        """
    ).fetchone()["n"]
    orphan_edges = conn.execute(
        """
        SELECT COUNT(*) AS n FROM kg_edges e
        LEFT JOIN documents d ON d.id = e.document_id
        LEFT JOIN chunks c ON c.id = e.chunk_id
        WHERE d.id IS NULL OR c.id IS NULL
        """
    ).fetchone()["n"]
    assert orphan_entities == 0
    assert orphan_edges == 0
    conn.close()


def test_build_kg_dedupes_entity_identity_but_keeps_edge_provenance(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    p = tmp_path / "dup.md"
    p.write_text(
        "# Water\n\nA filter purifies water.\n\n## Again\n\nA filter purifies water.\n",
        encoding="utf-8",
    )
    ingest_file(conn, p)
    build_kg(conn, DeterministicFakeExtractor(), built_at="2026-12-22T00:00:00+00:00")

    waters = query_entity(conn, "water", type="Material")
    assert len(waters) == 1

    # Same relation appears in two chunks -> two edge rows with different chunk provenance.
    edge_rows = conn.execute(
        """
        SELECT e.relation, e.chunk_id
        FROM kg_edges e
        JOIN kg_entities s ON s.id = e.src_id
        JOIN kg_entities d ON d.id = e.dst_id
        WHERE s.name = 'filter' AND d.name = 'water' AND e.relation = 'purifies'
        ORDER BY e.chunk_id
        """
    ).fetchall()
    assert len(edge_rows) == 2
    assert edge_rows[0]["chunk_id"] != edge_rows[1]["chunk_id"]
    conn.close()


def test_build_kg_edges_only_between_existing_entities(tmp_path: Path) -> None:
    conn, _a, _b = _seed_library(tmp_path)
    build_kg(conn, DeterministicFakeExtractor(), built_at="2026-12-22T00:00:00+00:00")

    dangling = conn.execute(
        """
        SELECT COUNT(*) AS n FROM kg_edges e
        LEFT JOIN kg_entities s ON s.id = e.src_id
        LEFT JOIN kg_entities d ON d.id = e.dst_id
        WHERE s.id IS NULL OR d.id IS NULL
        """
    ).fetchone()["n"]
    assert dangling == 0

    # Also confirm via neighbors() on a known entity.
    water = query_entity(conn, "water", type="Material")
    assert len(water) == 1
    n = neighbors(conn, int(water[0]["id"]))
    assert n
    assert all(r["src_name"] and r["dst_name"] for r in n)
    conn.close()


def test_build_kg_empty_library(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    result = build_kg(conn, DeterministicFakeExtractor(), built_at="2026-12-22T00:00:00+00:00")

    assert result["documents"] == 0
    assert result["chunks"] == 0
    assert result["entities"] == 0
    assert result["edges"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM kg_entities").fetchone()["n"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM kg_edges").fetchone()["n"] == 0
    conn.close()


def test_build_kg_rebuild_clears_stale_rows(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    p = tmp_path / "note.txt"
    p.write_text("A filter purifies water.", encoding="utf-8")
    ingest_file(conn, p)
    build_kg(conn, DeterministicFakeExtractor(), built_at="2026-12-22T00:00:00+00:00")

    # Replace content and re-ingest as a new DB scenario: use a fresh DB to
    # model "same extractor, different sources" deterministically.
    conn.close()

    other = tmp_path / "other"
    other.mkdir()
    conn2 = _db(other)
    p2 = other / "note.txt"
    p2.write_text("Fire causes smoke.", encoding="utf-8")
    ingest_file(conn2, p2)
    result = build_kg(conn2, DeterministicFakeExtractor(), built_at="2026-12-22T00:00:00+00:00")

    names = {row["name"] for row in conn2.execute("SELECT name FROM kg_entities").fetchall()}
    assert "filter" not in names
    assert "water" not in names
    assert {"fire", "smoke"}.issubset(names)
    assert result["entities"] == len(names)
    conn2.close()
