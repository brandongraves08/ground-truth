"""Source-grounded chat over the local Ground Truth library.

The chat layer retrieves local chunks, asks a local model to answer only from
those sources, and maps citations back to manifest Citation objects. It never
falls back to cloud and never raises for model unavailability/no-sources cases;
those are reported as structured statuses.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from typing import Sequence

from ground_truth.library.manifest import Citation
from ground_truth.rag.embed import Embedder
from ground_truth.rag.retrieve import RetrievalResult, RetrievedChunk, retrieve

from .client import LocalModelClient, ModelUnavailable


_NOT_COVERED_SENTINEL = "NOT COVERED"


@dataclass(slots=True)
class ChatAnswer:
    """Structured answer from the grounded chat layer."""

    text: str
    citations: list[Citation] = field(default_factory=list)
    status: str = "answered"  # answered|not_covered|model_unavailable|no_sources
    mode: str = "keyword"  # hybrid|keyword

    def to_dict(self) -> dict[str, object]:
        return {
            "text": self.text,
            "citations": [c.to_dict() for c in self.citations],
            "status": self.status,
            "mode": self.mode,
        }


def _citation_for_chunk(chunk: RetrievedChunk) -> Citation:
    return Citation(
        document_id=chunk.document_id,
        title=chunk.title,
        path=chunk.path,
        page=chunk.page,
        section=chunk.section,
        chunk_id=chunk.chunk_id,
    )


def _format_source(n: int, chunk: RetrievedChunk) -> str:
    title = chunk.title or chunk.path
    location_parts: list[str] = []
    if chunk.page is not None:
        location_parts.append(f"page {chunk.page}")
    if chunk.section:
        location_parts.append(f"section {chunk.section}")
    location = ", ".join(location_parts) if location_parts else "location unknown"
    # Keep source text bounded to avoid prompt blowups.
    text = " ".join((chunk.text or "").split())
    if len(text) > 1600:
        text = text[:1597] + "..."
    return f"[{n}] {title} ({location})\n{text}"


def _build_messages(question: str, items: Sequence[RetrievedChunk]) -> list[dict[str, str]]:
    sources_block = "\n\n".join(_format_source(i + 1, item) for i, item in enumerate(items))
    system = (
        "You are Ground Truth, a local source-grounded assistant. "
        "Answer ONLY using the numbered sources provided. "
        "Do not use outside knowledge. "
        "Every factual claim must cite the supporting source number(s) like [1] or [1][2]. "
        "If the sources do not contain the answer, reply with exactly: NOT COVERED "
        "and nothing else. "
        "Be concise and factual."
    )
    user = (
        f"Question:\n{question.strip()}\n\n"
        f"Sources:\n{sources_block}\n\n"
        "Instructions:\n"
        "- Use only the sources above.\n"
        "- Cite source numbers like [1].\n"
        "- If the sources do not answer the question, reply exactly: NOT COVERED"
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


_CITATION_RE = re.compile(r"\[(\d+)\]")


def _extract_citation_indexes(text: str, max_n: int) -> list[int]:
    seen: set[int] = set()
    ordered: list[int] = []
    for m in _CITATION_RE.finditer(text or ""):
        try:
            n = int(m.group(1))
        except ValueError:
            continue
        if 1 <= n <= max_n and n not in seen:
            seen.add(n)
            ordered.append(n)
    return ordered


def _is_not_covered(text: str) -> bool:
    normalized = " ".join((text or "").strip().split()).upper()
    normalized = normalized.rstrip(".! ")
    return normalized == _NOT_COVERED_SENTINEL


def answer(
    conn: sqlite3.Connection,
    question: str,
    *,
    client: LocalModelClient | None = None,
    embedder: Embedder | None = None,
    k: int = 8,
) -> ChatAnswer:
    """Answer a question using local retrieval and a local model.

    Statuses:
    - no_sources: retrieval returned nothing; no model call.
    - model_unavailable: no client or local model could not be used.
    - not_covered: model indicated the provided sources do not answer.
    - answered: model answered from sources; citations mapped from [n] refs.
    """
    result: RetrievalResult = retrieve(conn, question, k=k, embedder=embedder)
    mode = result.mode or "keyword"
    items = list(result.items)

    if not items:
        return ChatAnswer(
            text=(
                "No relevant sources were found in the local library for this question. "
                "Import relevant documents or try a different query."
            ),
            citations=[],
            status="no_sources",
            mode=mode,
        )

    if client is None:
        return ChatAnswer(
            text=(
                "A local model is not configured, so Ground Truth cannot generate an answer. "
                "Local sources were found, but no cloud fallback is used."
            ),
            citations=[],
            status="model_unavailable",
            mode=mode,
        )

    messages = _build_messages(question, items)
    try:
        completion = client.chat(messages, temperature=0)
    except ModelUnavailable:
        return ChatAnswer(
            text=(
                "The local model is unavailable, so Ground Truth cannot generate an answer right now. "
                "Local sources were found, but no cloud fallback is used."
            ),
            citations=[],
            status="model_unavailable",
            mode=mode,
        )

    content = (completion.content or "").strip()
    if _is_not_covered(content):
        # Be explicit and still give the user the sources we checked? The contract
        # says "text explaining it" and to map cited [n] to citations; NOT COVERED
        # means no cited answer. Return no citations to avoid implying support.
        return ChatAnswer(
            text=(
                "The local sources retrieved for this question do not contain enough "
                "information to answer it."
            ),
            citations=[],
            status="not_covered",
            mode=mode,
        )

    cited_indexes = _extract_citation_indexes(content, max_n=len(items))
    citations = [_citation_for_chunk(items[i - 1]) for i in cited_indexes]

    # If the model answered but gave no valid citation markers, keep the answer but
    # expose the retrieved sources as citations in order so the response is still
    # source-grounded/auditable rather than citation-less.
    if not citations and content:
        citations = [_citation_for_chunk(item) for item in items]

    return ChatAnswer(
        text=content,
        citations=citations,
        status="answered",
        mode=mode,
    )


__all__ = ["ChatAnswer", "answer"]
