"""Embedding interfaces for Ground Truth RAG.

The real embedding model is injected later. Tests use
:class:`DeterministicTestEmbedder`, which produces stable hash-based vectors
and requires no model downloads.
"""

from __future__ import annotations

import hashlib
import math
from typing import Protocol, runtime_checkable


@runtime_checkable
class Embedder(Protocol):
    """Protocol for text embedding backends."""

    name: str

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts into dense vectors.

        Returns one vector per input text, in the same order. All vectors must
        have the same dimension.
        """
        ...


class DeterministicTestEmbedder:
    """Stable hash-based embedder for tests.

    Not semantically meaningful; it exists so the indexing/retrieval plumbing
    can be exercised deterministically without a real model.
    """

    name = "deterministic-test"

    def __init__(self, dim: int = 16) -> None:
        if dim <= 0:
            raise ValueError("dim must be positive")
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        # Expand a stable hash into `dim` floats in [-1, 1], then L2-normalize.
        # SHA-256 gives us 32 bytes; cycle if dim is larger.
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        raw: list[float] = []
        for i in range(self.dim):
            byte = digest[i % len(digest)]
            # Mix position in so dimensions aren't identical when dim > len(digest).
            mixed = (byte ^ ((i * 131) & 0xFF)) / 255.0
            raw.append(mixed * 2.0 - 1.0)
        norm = math.sqrt(sum(x * x for x in raw))
        if norm == 0:
            # Degenerate case (should not happen with this construction); return
            # a unit vector to keep downstream math well-defined.
            raw[0] = 1.0
            norm = 1.0
        return [x / norm for x in raw]


__all__ = ["Embedder", "DeterministicTestEmbedder"]
