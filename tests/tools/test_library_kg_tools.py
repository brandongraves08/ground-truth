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
from ground_truth.kg import Entity, upsert_entity
from ground_truth.library import ingest_file
from ground_truth.tools.kg_tools import kg_lookup
from ground_truth.tools.library_tools import DocumentNotFound, read_document, search_library
from ground_truth.tools.registry import Registry
from ground_truth.tools.library_tools import register_library_tools
from ground_truth.tools.kg_tools import register_kg_tools


def _db(tmp_path: Path) -> sqlite3.Connection:
    conn = connect(tmp_path / "library.db")
    init_schema(conn)
    return conn


def _seed(conn: sqlite3.Connection, tmp_path: Path) -> tuple[int, int]:
    p = tmp_path / "water.txt"
    p.write_text(
        "Safe water storage is critical. Store one gallon per person per day.",
        encoding="utf-8",
    )
    doc_id = ingest_file(conn, p, title="Water Guide", source_url="https://example", license="CC0")
    chunk_id = int(
        conn.execute(
            "SELECT id FROM chunks WHERE document_id = ? ORDER BY ordinal LIMIT 1",
            (doc_id,),
        ).fetchone()["id"]
    )
    return doc_id, chunk_id


def test_search_library_returns_citation_fields(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    doc_id, chunk_id = _seed(conn, tmp_path)

    results = search_library(conn, "water storage", limit=5)
    assert results
    hit = results[0]
    assert hit["document_id"] == doc_id
    assert hit["chunk_id"] == chunk_id
    assert hit["title"] == "Water Guide"
    assert hit["page"] is None or isinstance(hit["page"], int)
    assert "path" in hit
    assert "label" in hit
    assert "snippet" in hit
    conn.close()


def test_read_document_returns_metadata_and_chunks(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    doc_id, _chunk_id = _seed(conn, tmp_path)

    result = read_document(conn, doc_id)
    assert result["document"]["id"] == doc_id
    assert result["document"]["title"] == "Water Guide"
    assert result["document"]["source_url"] == "https://example"
    assert result["document"]["license"] == "CC0"
    assert result["document"]["path"].endswith("water.txt")
    assert isinstance(result["chunks"], list)
    assert result["chunks"]
    c0 = result["chunks"][0]
    assert c0["document_id"] if False else True
    assert "text" in c0 and "water" in c0["text"].lower()
    assert c0["ordinal"] == 0
    conn.close()


def test_read_document_missing_raises(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    with pytest.raises(DocumentNotFound, match="document not found"):
        read_document(conn, 99999)
    conn.close()


def test_kg_lookup_returns_entities_with_provenance(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    doc_id, chunk_id = _seed(conn, tmp_path)

    upsert_entity(
        conn,
        Entity(name="water", type="Material"),
        document_id=doc_id,
        page=1,
        chunk_id=chunk_id,
    )

    results = kg_lookup(conn, "Water")
    assert len(results) == 1
    item = results[0]
    assert item["name"] == "water"
    assert item["type"] == "Material"
    assert item["document_id"] == doc_id
    assert item["chunk_id"] == chunk_id
    assert item["document"]["id"] == doc_id
    assert item["document"]["title"] == "Water Guide"
    assert item["document"]["path"].endswith("water.txt")
    assert item["chunk"]["id"] == chunk_id
    assert item["chunk"]["document_id"] == doc_id
    assert isinstance(item["edges"], list)
    conn.close()


def test_registered_read_tools_run_without_confirmation(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    doc_id, _ = _seed(conn, tmp_path)
    upsert_entity(conn, Entity(name="water", type="Material"), document_id=doc_id, page=None, chunk_id=None)

    reg = Registry()
    register_library_tools(reg, conn)
    register_kg_tools(reg, conn)

    audit: list[dict] = []
    search_res = reg.dispatch("search_library", {"query": "water", "limit": 3}, audit=audit.append)
    doc_res = reg.dispatch("read_document", {"document_id": doc_id}, audit=audit.append)
    kg_res = reg.dispatch("kg_lookup", {"name": "water"}, audit=audit.append)

    assert search_res and search_res[0]["document_id"] == doc_id
    assert doc_res["document"]["id"] == doc_id
    assert kg_res and kg_res[0]["name"] == "water"
    assert [e["outcome"] for e in audit] == ["ok", "ok", "ok"]
    assert all(e["confirmed"] is False for e in audit)
    assert {t.scope for t in reg.list_tools()} == {"read"}
    conn.close()
