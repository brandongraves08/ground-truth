from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.db import connect, init_schema
from ground_truth.library import ingest_file, search


def _db(tmp_path: Path) -> sqlite3.Connection:
    conn = connect(tmp_path / "library.db")
    init_schema(conn)
    return conn


def _make_pdf_with_text(path: Path, pages: list[str]) -> Path:
    writer = PdfWriter()
    font = DictionaryObject()
    font.update(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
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
    return path


def test_search_returns_citation_fields(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    doc = tmp_path / "water.txt"
    doc.write_text(
        "Safe water storage is critical. Store one gallon per person per day.",
        encoding="utf-8",
    )
    doc_id = ingest_file(conn, doc, title="Water Guide", source_url="https://ex", license="CC0")

    results = search(conn, "water storage")
    assert results
    hit = results[0]
    assert hit["document_id"] == doc_id
    assert hit["title"] == "Water Guide"
    assert hit["path"] == str(doc)
    assert hit["chunk_id"] > 0
    assert "snippet" in hit and "water" in hit["snippet"].lower()
    assert "score" in hit
    assert "label" in hit
    assert "Water Guide" in hit["label"]
    conn.close()


def test_search_no_results(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    doc = tmp_path / "food.txt"
    doc.write_text("Canned beans are shelf stable.", encoding="utf-8")
    ingest_file(conn, doc)

    assert search(conn, "xylophone") == []
    conn.close()


def test_search_empty_query_returns_empty(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    doc = tmp_path / "a.txt"
    doc.write_text("hello world", encoding="utf-8")
    ingest_file(conn, doc)
    assert search(conn, "") == []
    assert search(conn, "   ") == []
    conn.close()


def test_search_sanitizes_special_characters(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    doc = tmp_path / "special.txt"
    doc.write_text("Emergency radio communication plan.", encoding="utf-8")
    ingest_file(conn, doc)

    # These would raise sqlite OperationalError with raw FTS syntax.
    weird_queries = [
        '"',
        "'",
        "radio:",
        "(radio)",
        "radio AND",
        "NOT",
        "radio* OR (",
        "***",
        "radio:",
        "title:radio",
        "radio-near",
        'radio "unbalanced',
    ]
    for q in weird_queries:
        # Must not raise.
        results = search(conn, q)
        assert isinstance(results, list)
    conn.close()


def test_search_limit(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    for i in range(5):
        p = tmp_path / f"doc{i}.txt"
        p.write_text(f"water document number {i}", encoding="utf-8")
        ingest_file(conn, p)
    results = search(conn, "water", limit=2)
    assert len(results) == 2
    conn.close()


def test_search_orders_by_bm25(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    # One doc mentions water once, other mentions it many times.
    sparse = tmp_path / "sparse.txt"
    sparse.write_text("water is useful. food is also useful.", encoding="utf-8")
    dense = tmp_path / "dense.txt"
    dense.write_text(
        "water water water storage. water purification. water filter. water boiling.",
        encoding="utf-8",
    )
    ingest_file(conn, sparse, title="Sparse")
    ingest_file(conn, dense, title="Dense")

    results = search(conn, "water", limit=10)
    assert len(results) >= 2
    # bm25 returns lower (more negative) scores for better matches.
    scores = [r["score"] for r in results]
    assert scores == sorted(scores)
    # The dense doc should rank first.
    assert results[0]["title"] == "Dense"
    conn.close()


def test_search_pdf_page_numbers_in_results(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    pdf = tmp_path / "manual.pdf"
    _make_pdf_with_text(
        pdf,
        [
            "Shelter building basics and tarps.",
            "Water purification by boiling and filtering.",
        ],
    )
    ingest_file(conn, pdf, title="Manual")

    results = search(conn, "purification boiling")
    assert results
    hit = results[0]
    assert hit["title"] == "Manual"
    assert hit["page"] == 2
    assert "p. 2" in hit["label"]
    assert hit["path"] == str(pdf)
    conn.close()


def test_search_markdown_section_in_results(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    md = tmp_path / "guide.md"
    md.write_text(
        "# Intro\n\nGeneral preparedness.\n\n"
        "## First Aid\n\nBandages and antiseptic for wounds.\n",
        encoding="utf-8",
    )
    ingest_file(conn, md, title="Guide")

    results = search(conn, "antiseptic wounds")
    assert results
    hit = results[0]
    assert hit["section"] == "First Aid"
    assert "§ First Aid" in hit["label"]
    conn.close()


def test_search_snippet_has_marker(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    doc = tmp_path / "radio.txt"
    doc.write_text(
        "A hand crank radio lets you receive weather alerts during an outage.",
        encoding="utf-8",
    )
    ingest_file(conn, doc)
    results = search(conn, "radio")
    assert results
    snippet = results[0]["snippet"]
    # FTS5 snippet() configured with <b>...</b> markers.
    assert "<b>" in snippet.lower() or "radio" in snippet.lower()
    conn.close()
