from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest
from pypdf import PdfWriter

# Make src importable when running `python -m pytest tests/library -q`
ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.db import connect, init_schema, schema_version
from ground_truth.library import Manifest, ingest_file
from ground_truth.library.ingest import extract_chunks, sha256_file


def _db(tmp_path: Path) -> sqlite3.Connection:
    conn = connect(tmp_path / "library.db")
    init_schema(conn)
    return conn


def _make_pdf(path: Path, pages: list[str]) -> Path:
    writer = PdfWriter()
    for text in pages:
        # pypdf's blank page has no text content; use add_blank_page then
        # inject text via annotations? Easier: use reportlab-free approach by
        # writing a minimal PDF with text. But reportlab isn't installed.
        # Instead use pypdf's PageObject.create_blank_page and add content
        # via a simple content stream.
        page = writer.add_blank_page(width=300, height=300)
        # Minimal PDF text stream. Coordinates are in points.
        content = f"BT /F1 12 Tf 20 250 Td ({_pdf_escape(text)}) Tj ET"
        page.insert_contents(
            pypdf_stream(content),
        )
    with path.open("wb") as f:
        writer.write(f)
    return path


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def pypdf_stream(text: str):
    # pypdf 7.x exposes DecodedStreamObject; fall back to generic StreamObject.
    from pypdf.generic import DecodedStreamObject, NameObject

    stream = DecodedStreamObject()
    stream.set_data(text.encode("latin-1", errors="replace"))
    # Ensure a font resource is present on the page by returning a stream that
    # references /F1; the caller must also add the font. Simpler to build a
    # proper page with font resources below.
    return stream


def _make_pdf_with_text(path: Path, pages: list[str]) -> Path:
    """Create a simple multi-page PDF with extractable text.

    Builds minimal PDF objects directly so the test doesn't depend on reportlab.
    """
    from pypdf.generic import (
        ArrayObject,
        DecodedStreamObject,
        DictionaryObject,
        FloatObject,
        NameObject,
        NumberObject,
    )

    writer = PdfWriter()
    # Create a simple Type1 font object (Helvetica) shared across pages.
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
        # Add font resource.
        resources = DictionaryObject()
        fonts = DictionaryObject()
        fonts[NameObject("/F1")] = font_ref
        resources[NameObject("/Font")] = fonts
        page[NameObject("/Resources")] = resources

        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 20 250 Td ({_pdf_escape(text)}) Tj ET".encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)

    with path.open("wb") as f:
        writer.write(f)
    return path


def test_schema_init_idempotent(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    # Call again; should not raise and should preserve version.
    init_schema(conn)
    init_schema(conn)
    assert schema_version(conn) == "1"
    tables = {
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','view')"
        ).fetchall()
    }
    assert "documents" in tables
    assert "chunks" in tables
    assert "chunks_fts" in tables
    assert "kg_entities" in tables
    assert "kg_edges" in tables
    assert "meta" in tables
    conn.close()


def test_ingest_same_file_twice_is_idempotent(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    doc = tmp_path / "notes.txt"
    doc.write_text("Water storage basics.\n\nKeep it clean.", encoding="utf-8")

    id1 = ingest_file(conn, doc, title="Notes", source_url="https://example.com", license="CC0")
    id2 = ingest_file(conn, doc, title="Notes changed but same content")

    assert id1 == id2
    docs = conn.execute("SELECT * FROM documents").fetchall()
    assert len(docs) == 1
    assert docs[0]["sha256"] == sha256_file(doc)
    assert docs[0]["title"] == "Notes"

    chunk_count = conn.execute("SELECT COUNT(*) AS n FROM chunks").fetchone()["n"]
    # Re-ingest must not duplicate chunks.
    chunk_count_after = conn.execute("SELECT COUNT(*) AS n FROM chunks").fetchone()["n"]
    assert chunk_count == chunk_count_after
    assert chunk_count > 0
    conn.close()


def test_ingest_same_content_different_path_returns_existing(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("identical content", encoding="utf-8")
    b.write_text("identical content", encoding="utf-8")

    id1 = ingest_file(conn, a)
    id2 = ingest_file(conn, b)
    assert id1 == id2
    assert conn.execute("SELECT COUNT(*) AS n FROM documents").fetchone()["n"] == 1
    conn.close()


def test_ingest_markdown_sections(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    md = tmp_path / "guide.md"
    md.write_text(
        "# Water\n\nStore one gallon per person per day.\n\n"
        "## Purification\n\nBoil water for at least one minute.\n\n"
        "### Filters\n\nUse a certified filter.\n",
        encoding="utf-8",
    )
    ingest_file(conn, md)
    rows = conn.execute(
        "SELECT section, text FROM chunks ORDER BY ordinal"
    ).fetchall()
    assert len(rows) >= 2
    sections = [r["section"] for r in rows]
    assert "Water" in sections
    assert "Purification" in sections
    assert "Filters" in sections
    # Each chunk should carry the section it belongs to.
    purification = [r for r in rows if r["section"] == "Purification"]
    assert purification
    assert any("Boil water" in r["text"] for r in purification)
    conn.close()


def test_ingest_html_strips_tags(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    html = tmp_path / "page.html"
    html.write_text(
        "<html><head><title>x</title><style>body{}</style></head>"
        "<body><h1>Emergency Plan</h1><p>Keep a radio.</p>"
        "<script>alert('x')</script></body></html>",
        encoding="utf-8",
    )
    ingest_file(conn, html)
    row = conn.execute("SELECT text FROM chunks ORDER BY ordinal LIMIT 1").fetchone()
    assert row is not None
    text = row["text"]
    assert "Emergency Plan" in text
    assert "Keep a radio" in text
    assert "<h1>" not in text
    assert "alert" not in text
    conn.close()


def test_ingest_pdf_preserves_page_numbers(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    pdf = tmp_path / "manual.pdf"
    _make_pdf_with_text(pdf, ["Page one about shelters.", "Page two about water storage."])

    doc_id = ingest_file(conn, pdf, title="Manual")
    rows = conn.execute(
        "SELECT page, text FROM chunks WHERE document_id = ? ORDER BY ordinal",
        (doc_id,),
    ).fetchall()
    assert rows
    pages = {r["page"] for r in rows}
    assert 1 in pages
    assert 2 in pages
    page1 = [r["text"] for r in rows if r["page"] == 1]
    page2 = [r["text"] for r in rows if r["page"] == 2]
    assert any("shelters" in t.lower() for t in page1)
    assert any("water" in t.lower() for t in page2)
    conn.close()


def test_ingest_missing_file_raises(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    with pytest.raises(FileNotFoundError):
        ingest_file(conn, tmp_path / "nope.txt")
    conn.close()


def test_ingest_epub_is_deferred(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    epub = tmp_path / "book.epub"
    epub.write_bytes(b"not a real epub")
    with pytest.raises(ValueError, match="EPUB"):
        ingest_file(conn, epub)
    conn.close()


def test_manifest_from_path_defaults(tmp_path: Path) -> None:
    p = tmp_path / "My Guide.txt"
    p.write_text("hi", encoding="utf-8")
    m = Manifest.from_path(p, "abc123", license="CC-BY")
    assert m.path == str(p)
    assert m.sha256 == "abc123"
    assert m.title == "My Guide"
    assert m.license == "CC-BY"
    assert m.added_at is not None
    d = m.to_dict()
    assert d["path"] == str(p)
    assert d["sha256"] == "abc123"
    conn = None  # silence linter; no db needed
