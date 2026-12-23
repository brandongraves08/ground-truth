"""RAG layer: embedding, vector index, and hybrid retrieval."""

from .embed import DeterministicTestEmbedder, Embedder
from .index import IndexBuildResult, build_index, index_status, vec_available
from .retrieve import RetrievalResult, RetrievedChunk, retrieve

__all__ = [
    "DeterministicTestEmbedder",
    "Embedder",
    "IndexBuildResult",
    "build_index",
    "index_status",
    "vec_available",
    "RetrievalResult",
    "RetrievedChunk",
    "retrieve",
]
