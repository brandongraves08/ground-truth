from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.db import connect, init_schema
from ground_truth.library import ingest_file
from ground_truth.rag.embed import DeterministicTestEmbedder
from ground_truth.rag.index import build_index
from ground_truth.rag.retrieve import retrieve


def _db(tmp_path: Path) -> sqlite3.Connection:
    conn = connect(tmp_path / "library.db")
    init_schema(conn)
    return conn


def _seed_doc(conn: sqlite3.Connection, tmp_path: Path, name: str, text: str, title: str | None = None) -> int:
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return ingest_file(conn, p, title=title or name)


def test_keyword_only_when_no_embedder(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    _seed_doc(conn, tmp_path, "water.txt", "Safe water storage. Store one gallon per person per day.", title="Water Guide")

    result = retrieve(conn, "water storage", k=5, embedder=None)
    assert result.mode == "keyword"
    assert result.items
    hit = result.items[0]
    assert hit.title == "Water Guide"
    assert hit.document_id > 0
    assert hit.chunk_id > 0
    assert hit.path.endswith("water.txt")
    assert "water" in hit.text.lower()
    assert hit.score > 0
    conn.close()


def test_keyword_only_degrades_when_vec_unavailable(tmp_path: Path, monkeypatch) -> None:
    conn = _db(tmp_path)
    _seed_doc(conn, tmp_path, "radio.txt", "Emergency radio communication plan and weather alerts.", title="Radio")

    import ground_truth.rag.index as idx

    monkeypatch.setattr(idx, "_load_sqlite_vec", lambda conn: (False, "no sqlite-vec in test"))
    # Also force the probe to report unavailable on this connection.
    monkeypatch.setattr(idx, "vec_available", lambda conn: (False, "no sqlite-vec in test"))

    result = retrieve(conn, "radio alerts", k=5, embedder=DeterministicTestEmbedder(dim=16))
    assert result.mode == "keyword"
    assert result.items
    assert "degraded" in result.message.lower() or "keyword" in result.message.lower()
    assert any("radio" in it.text.lower() for it in result.items)
    conn.close()


def test_hybrid_retrieval_returns_results_with_citations(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    _seed_doc(conn, tmp_path, "water.txt", "Water purification by boiling. Boil for one minute.", title="Water")
    _seed_doc(conn, tmp_path, "food.txt", "Canned beans and rice are shelf stable foods.", title="Food")
    _seed_doc(conn, tmp_path, "radio.txt", "Emergency radio receives weather alerts.", title="Radio")

    emb = DeterministicTestEmbedder(dim=16)
    build = build_index(conn, emb)
    assert build.status == "ok"
    assert build.embedded > 0

    result = retrieve(conn, "water boiling purification", k=5, embedder=emb)
    assert result.mode == "hybrid"
    assert result.items
    # Top hit should come from the water document (keyword signal is strong).
    assert result.items[0].title == "Water"
    # Citation fields populated on every item.
    for item in result.items:
        assert item.chunk_id > 0
        assert item.document_id > 0
        assert item.path
        assert item.text
        assert isinstance(item.score, float)
        assert item.score > 0
    conn.close()


def test_hybrid_rrf_fusion_orders_relevant_first(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    # Dense/relevant doc.
    _seed_doc(
        conn,
        tmp_path,
        "dense.txt",
        "water water water purification boiling filter water storage water safety",
        title="Dense",
    )
    # Sparse/less relevant.
    _seed_doc(
        conn,
        tmp_path,
        "sparse.txt",
        "food storage and gardening tips for spring",
        title="Sparse",
    )
    emb = DeterministicTestEmbedder(dim=16)
    build_index(conn, emb)

    result = retrieve(conn, "water purification", k=5, embedder=emb)
    assert result.mode == "hybrid"
    assert result.items
    assert result.items[0].title == "Dense"
    # Scores should be descending.
    scores = [it.score for it in result.items]
    assert scores == sorted(scores, reverse=True)
    conn.close()


def test_retrieve_empty_library(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    # No docs indexed.
    result = retrieve(conn, "anything", k=5, embedder=None)
    assert result.mode == "keyword"
    assert result.items == []
    conn.close()


def test_retrieve_empty_query(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    _seed_doc(conn, tmp_path, "a.txt", "hello world")
    result = retrieve(conn, "", k=5, embedder=None)
    assert result.items == []
    result2 = retrieve(conn, "   ", k=5, embedder=DeterministicTestEmbedder(dim=16))
    assert result2.items == []
    conn.close()


def test_retrieve_respects_k(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    for i in range(6):
        _seed_doc(conn, tmp_path, f"d{i}.txt", f"water storage document number {i} with water", title=f"D{i}")
    emb = DeterministicTestEmbedder(dim=16)
    build_index(conn, emb)
    result = retrieve(conn, "water", k=2, embedder=emb)
    assert len(result.items) <= 2
    conn.close()


def test_retrieve_citation_fields_populated_for_pdf_page(tmp_path: Path) -> None:
    # Use the same PDF helper pattern as existing tests to verify page citation flows through.
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    def make_pdf(path: Path, pages: list[str]) -> None:
        writer = PdfWriter()
        font = DictionaryObject()
        font.update({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        font_ref = writer._add_object(font)
        for text in pages:
            page = writer.add_blank_page(width=300, height=300)
            resources = DictionaryObject()
            fonts = DictionaryObject()
            fonts[NameObject("/F1")] = font_ref
            resources[NameObject("/Font")] = fonts
            page[NameObject("/Resources")] = resources
            stream = DecodedStreamObject()
            safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream.set_data(f"BT /F1 12 Tf 20 250 Td ({safe}) Tj ET".encode("latin-1"))
            page[NameObject("/Contents")] = writer._add_object(stream)
        with path.open("wb") as f:
            writer.write(f)

    conn = _db(tmp_path)
    pdf = tmp_path / "manual.pdf"
    make_pdf(pdf, ["Shelter basics and tarps.", "Water purification by boiling and filtering."])
    ingest_file(conn, pdf, title="Manual")

    emb = DeterministicTestEmbedder(dim=16)
    build = build_index(conn, emb)
    assert build.status == "ok"

    result = retrieve(conn, "purification boiling filtering", k=5, embedder=emb)
    assert result.items
    # Find the page-2 hit.
    page2_hits = [it for it in result.items if it.page == 2]
    assert page2_hits, f"expected a page 2 hit, got: {[(it.page, it.title) for it in result.items]}"
    hit = page2_hits[0]
    assert hit.title == "Manual"
    assert hit.path == str(pdf)
    assert hit.document_id > 0
    assert hit.chunk_id > 0
    conn.close()


def test_natural_language_question_matches_content_words(tmp_path: Path) -> None:
    """Regression: a question full of stopwords must still find a matching chunk."""
    conn = _db(tmp_path)
    _seed_doc(conn, tmp_path, "power.md", "# Generator safety\n\nNever run a generator indoors or in a garage.\n")
    result = retrieve(conn, "Can I run a generator in the garage?", k=5)
    assert result.mode == "keyword"
    assert result.items, "expected a hit for a natural-language question"
    assert any("generator" in it.text.lower() for it in result.items[:2])
    conn.close()
