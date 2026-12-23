"""Document ingestion into the Ground Truth library.

Supported formats (text extraction): .txt, .md, .html/.htm, .pdf.
EPUB is deferred (noted in README/plan scope); attempting to ingest .epub
raises a clear ValueError so callers can report it.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable, Optional

from pypdf import PdfReader

from .manifest import Manifest, utc_now_iso

SUPPORTED_EXTENSIONS = {".txt", ".md", ".html", ".htm", ".pdf"}
DEFERRED_EXTENSIONS = {".epub"}

# Chunking tuned for small local docs; keeps chunks small enough for FTS
# snippets while preserving page/section provenance.
MAX_CHUNK_CHARS = 1200
CHUNK_OVERLAP_CHARS = 150


@dataclass(slots=True)
class Chunk:
    ordinal: int
    page: Optional[int]
    section: Optional[str]
    text: str
    start_offset: Optional[int]
    end_offset: Optional[int]


class _HTMLTextExtractor(HTMLParser):
    """Very small HTML-to-text extractor.

    Drops script/style/noscript content and collapses whitespace. This is not a
    full readability parser; it is deterministic and dependency-free for the
    offline-first core.
    """

    _SKIP_TAGS = {"script", "style", "noscript", "head", "meta", "link"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs):  # type: ignore[override]
        if tag.lower() in self._SKIP_TAGS:
            self._skip_depth += 1
            return
        if tag.lower() in {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self._parts.append("\n")

    def handle_endtag(self, tag: str):  # type: ignore[override]
        if tag.lower() in self._SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
            return
        if tag.lower() in {"p", "div", "li", "tr", "section", "article"}:
            self._parts.append("\n")

    def handle_data(self, data: str):  # type: ignore[override]
        if not self._skip_depth and data:
            self._parts.append(data)

    def get_text(self) -> str:
        text = "".join(self._parts)
        # Collapse runs of whitespace but preserve paragraph breaks.
        text = re.sub(r"[ \t\f\v]+", " ", text)
        text = re.sub(r" *\n *", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _normalize_text(text: str) -> str:
    # Normalize line endings and strip trailing spaces; keep internal blank
    # lines (they help paragraph chunking) but avoid huge empty runs.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+$", "", text, flags=re.MULTILINE)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _chunk_text(
    text: str,
    *,
    page: Optional[int] = None,
    section: Optional[str] = None,
    base_offset: int = 0,
    ordinal_start: int = 0,
    max_chars: int = MAX_CHUNK_CHARS,
    overlap: int = CHUNK_OVERLAP_CHARS,
) -> list[Chunk]:
    """Split text into overlapping chunks, preserving offsets."""
    if not text:
        return []
    chunks: list[Chunk] = []
    ordinal = ordinal_start
    # Prefer paragraph boundaries.
    paragraphs = re.split(r"\n\n+", text)
    buf = ""
    buf_start = 0
    cursor = 0

    def flush(force: bool = False) -> None:
        nonlocal buf, buf_start, ordinal
        if not buf.strip():
            buf = ""
            buf_start = cursor
            return
        if len(buf) <= max_chars or force:
            piece = buf.strip()
            if piece:
                # Compute offsets relative to the original text.
                rel_start = text.find(piece, max(buf_start - base_offset, 0))
                if rel_start == -1:
                    rel_start = max(buf_start - base_offset, 0)
                rel_end = rel_start + len(piece)
                chunks.append(
                    Chunk(
                        ordinal=ordinal,
                        page=page,
                        section=section,
                        text=piece,
                        start_offset=base_offset + rel_start,
                        end_offset=base_offset + rel_end,
                    )
                )
                ordinal += 1
            buf = ""
            buf_start = cursor

    for para in paragraphs:
        para = para.strip()
        if not para:
            cursor += 2
            continue
        candidate = f"{buf}\n\n{para}".strip() if buf else para
        if len(candidate) <= max_chars:
            if not buf:
                buf_start = text.find(para, cursor)
                if buf_start == -1:
                    buf_start = cursor
            buf = candidate
            cursor = buf_start + len(buf)
        else:
            flush()
            # Paragraph itself may be too large; hard-split it.
            start = 0
            while start < len(para):
                end = min(start + max_chars, len(para))
                # Try to break on whitespace.
                if end < len(para):
                    ws = para.rfind(" ", start + max_chars // 2, end)
                    if ws > start:
                        end = ws
                piece = para[start:end].strip()
                if piece:
                    rel_start = text.find(piece, start)
                    if rel_start == -1:
                        rel_start = start
                    rel_end = rel_start + len(piece)
                    chunks.append(
                        Chunk(
                            ordinal=ordinal,
                            page=page,
                            section=section,
                            text=piece,
                            start_offset=base_offset + rel_start,
                            end_offset=base_offset + rel_end,
                        )
                    )
                    ordinal += 1
                if end >= len(para):
                    break
                start = max(end - overlap, start + 1)
            buf = ""
            buf_start = cursor + len(para)
        cursor += len(para) + 2
    flush()

    # Ensure ordinals are contiguous from ordinal_start.
    for i, c in enumerate(chunks, start=ordinal_start):
        c.ordinal = i
    return chunks


def _extract_txt(path: Path) -> list[Chunk]:
    text = _normalize_text(path.read_text(encoding="utf-8", errors="replace"))
    return _chunk_text(text)


def _extract_markdown(path: Path) -> list[Chunk]:
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    chunks: list[Chunk] = []
    section: Optional[str] = None
    buf: list[str] = []
    buf_start = 0
    offset = 0
    ordinal = 0

    def flush_buf(end_offset: int) -> None:
        nonlocal buf, buf_start, ordinal
        body = _normalize_text("\n".join(buf))
        if body:
            new_chunks = _chunk_text(
                body,
                section=section,
                base_offset=buf_start,
                ordinal_start=ordinal,
            )
            chunks.extend(new_chunks)
            ordinal += len(new_chunks)
        buf = []
        buf_start = end_offset

    for line in lines:
        line_len = len(line) + 1  # +1 for the split newline
        m = re.match(r"^(#{1,6})\s+(.*\S)\s*$", line)
        if m:
            # Flush content accumulated under the previous section.
            flush_buf(offset)
            section = m.group(2).strip()
            buf_start = offset
            # Keep the heading line as part of the section's content so it is
            # searchable and gives context in snippets.
            buf = [line]
        else:
            buf.append(line)
        offset += line_len
    flush_buf(offset)

    if not chunks:
        # No headings / empty after normalization: fall back to plain text.
        return _chunk_text(_normalize_text(text))
    return chunks


def _extract_html(path: Path) -> list[Chunk]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    parser = _HTMLTextExtractor()
    parser.feed(raw)
    parser.close()
    text = _normalize_text(parser.get_text())
    return _chunk_text(text)


def _extract_pdf(path: Path) -> list[Chunk]:
    reader = PdfReader(str(path))
    chunks: list[Chunk] = []
    ordinal = 0
    for page_num, page in enumerate(reader.pages, start=1):
        try:
            page_text = page.extract_text() or ""
        except Exception:
            page_text = ""
        page_text = _normalize_text(page_text)
        if not page_text:
            continue
        page_chunks = _chunk_text(
            page_text,
            page=page_num,
            ordinal_start=ordinal,
        )
        # Guarantee page number is set (defensive).
        for c in page_chunks:
            c.page = page_num
        chunks.extend(page_chunks)
        ordinal += len(page_chunks)
    return chunks


def extract_chunks(path: str | Path) -> list[Chunk]:
    """Extract chunked text from a supported document."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext in DEFERRED_EXTENSIONS:
        raise ValueError(
            f"EPUB ingestion is deferred in this build (file: {p.name}). "
            "Convert to PDF/HTML/TXT/MD or add an EPUB extractor."
        )
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported format '{ext}' for {p.name}. "
            f"Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )
    if ext == ".txt":
        return _extract_txt(p)
    if ext == ".md":
        return _extract_markdown(p)
    if ext in {".html", ".htm"}:
        return _extract_html(p)
    if ext == ".pdf":
        return _extract_pdf(p)
    # Defensive; should be unreachable due to SUPPORTED_EXTENSIONS check.
    raise ValueError(f"Unhandled supported extension: {ext}")


def _existing_document_id(conn: sqlite3.Connection, sha256: str) -> Optional[int]:
    row = conn.execute(
        "SELECT id FROM documents WHERE sha256 = ? ORDER BY id LIMIT 1",
        (sha256,),
    ).fetchone()
    if row is None:
        return None
    return int(row["id"])


def ingest_file(
    conn: sqlite3.Connection,
    path: str | Path,
    *,
    source_url: Optional[str] = None,
    license: Optional[str] = None,
    title: Optional[str] = None,
) -> int:
    """Ingest a file into the library. Idempotent by sha256.

    Returns the document id (existing or newly created).
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Document not found: {p}")
    if not p.is_file():
        raise ValueError(f"Not a file: {p}")

    file_sha = sha256_file(p)
    existing = _existing_document_id(conn, file_sha)
    if existing is not None:
        return existing

    # Extract before writing so a parse failure doesn't leave a half-ingested
    # document row behind.
    chunks = extract_chunks(p)
    manifest = Manifest.from_path(
        p,
        file_sha,
        title=title,
        source_url=source_url,
        license=license,
        added_at=utc_now_iso(),
    )

    with conn:
        cur = conn.execute(
            """
            INSERT INTO documents(path, sha256, title, source_url, license, added_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                manifest.path,
                manifest.sha256,
                manifest.title,
                manifest.source_url,
                manifest.license,
                manifest.added_at,
            ),
        )
        document_id = int(cur.lastrowid)
        if chunks:
            conn.executemany(
                """
                INSERT INTO chunks(
                    document_id, ordinal, page, section, text, start_offset, end_offset
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        document_id,
                        c.ordinal,
                        c.page,
                        c.section,
                        c.text,
                        c.start_offset,
                        c.end_offset,
                    )
                    for c in chunks
                ],
            )
    return document_id


__all__ = [
    "Chunk",
    "extract_chunks",
    "ingest_file",
    "sha256_file",
    "SUPPORTED_EXTENSIONS",
    "DEFERRED_EXTENSIONS",
]
