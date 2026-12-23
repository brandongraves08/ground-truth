"""Knowledge-graph store, extraction protocol, and deterministic build."""

from .build import build_kg
from .extract import DeterministicFakeExtractor, Entity, Extractor, Relation
from .store import (
    clear_kg,
    get_entity,
    neighbors,
    query_entity,
    upsert_edge,
    upsert_edges,
    upsert_entity,
)

__all__ = [
    "Entity",
    "Relation",
    "Extractor",
    "DeterministicFakeExtractor",
    "build_kg",
    "upsert_entity",
    "upsert_edge",
    "upsert_edges",
    "query_entity",
    "get_entity",
    "neighbors",
    "clear_kg",
]
