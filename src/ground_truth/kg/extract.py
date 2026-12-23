"""Entity/relation extraction protocol and deterministic test extractor.

The KG builder depends only on this protocol. Real model-backed extractors
can be added later behind the same interface; tests use
``DeterministicFakeExtractor`` which requires no model or network.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol, Sequence, runtime_checkable


@dataclass(frozen=True, slots=True)
class Entity:
    """A named entity mention."""

    name: str
    type: str


@dataclass(frozen=True, slots=True)
class Relation:
    """A directed relation between two named entities."""

    src_name: str
    relation: str
    dst_name: str


@runtime_checkable
class Extractor(Protocol):
    """Extraction contract used by :func:`ground_truth.kg.build.build_kg`.

    Implementations must be deterministic for a given input text when they
    advertise the same ``name``/``version``. The builder records these values
    in ``meta`` so rebuilds can be audited.
    """

    name: str
    version: str

    def extract(self, text: str) -> list[Entity | Relation]:
        """Return entities/relations found in *text*."""


# A small, stable keyword taxonomy used only by the deterministic fake.
# It is intentionally boring: no ML, no network, no model.
_TYPE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Material": ("water", "food", "rice", "beans", "salt", "fuel", "battery", "batteries"),
    "Tool": ("filter", "radio", "flashlight", "stove", "knife"),
    "Hazard": ("fire", "flood", "smoke", "contamination"),
    "Action": ("boil", "store", "purify", "disinfect"),
    "Place": ("shelter", "home", "camp"),
}

_RELATION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?P<src>[A-Za-z][A-Za-z0-9_-]*)\s+(?:purifies|purify|cleans|clean)\s+(?P<dst>[A-Za-z][A-Za-z0-9_-]*)\b", re.IGNORECASE), "purifies"),
    (re.compile(r"\b(?P<src>[A-Za-z][A-Za-z0-9_-]*)\s+(?:to\s+)?(?:purify|clean)\s+(?P<dst>[A-Za-z][A-Za-z0-9_-]*)\b", re.IGNORECASE), "purifies"),
    (re.compile(r"\b(?P<src>[A-Za-z][A-Za-z0-9_-]*)\s+(?:stores|store|contains|contain|holds|hold)\s+(?P<dst>[A-Za-z][A-Za-z0-9_-]*)\b", re.IGNORECASE), "stores"),
    (re.compile(r"\b(?:store|keep)\s+(?P<dst>[A-Za-z][A-Za-z0-9_-]*)\b.*?\b(?:in|inside)\s+(?:a|an|the)\s+(?P<src>[A-Za-z][A-Za-z0-9_-]*)\b", re.IGNORECASE), "stores"),
    (re.compile(r"\b(?P<src>[A-Za-z][A-Za-z0-9_-]*)\s+(?:prevents|prevent|reduces|reduce)\s+(?P<dst>[A-Za-z][A-Za-z0-9_-]*)\b", re.IGNORECASE), "prevents"),
    (re.compile(r"\b(?P<src>[A-Za-z][A-Za-z0-9_-]*)\s+(?:causes|cause)\s+(?P<dst>[A-Za-z][A-Za-z0-9_-]*)\b", re.IGNORECASE), "causes"),
    (re.compile(r"\b(?P<src>[A-Za-z][A-Za-z0-9_-]*)\s+(?:needs|need|requires|require|uses|use)\s+(?P<dst>[A-Za-z][A-Za-z0-9_-]*)\b", re.IGNORECASE), "requires"),
)


def _norm_name(name: str) -> str:
    return name.strip().lower()


def _title_name(name: str) -> str:
    # Preserve readable names while making identity stable.
    cleaned = re.sub(r"\s+", " ", name.strip())
    return cleaned.lower()


class DeterministicFakeExtractor:
    """Regex/keyword extractor for tests.

    It recognizes a fixed vocabulary of entity keywords and a handful of
    relation sentence forms. The output is sorted and de-duplicated so the
    same input always yields the same result.
    """

    name = "deterministic-fake"
    version = "1"

    def extract(self, text: str) -> list[Entity | Relation]:
        if not text or not text.strip():
            return []

        found: dict[tuple[str, str], Entity] = {}
        lowered = text.lower()
        for etype, keywords in _TYPE_KEYWORDS.items():
            for kw in keywords:
                # Word-boundary match so "water" does not match "waterproof".
                if re.search(rf"\b{re.escape(kw)}\b", lowered):
                    name = _title_name(kw)
                    found[(name, etype)] = Entity(name=name, type=etype)

        relations: set[tuple[str, str, str]] = set()
        for pattern, rel in _RELATION_PATTERNS:
            for m in pattern.finditer(text):
                src = _norm_name(m.group("src"))
                dst = _norm_name(m.group("dst"))
                if not src or not dst or src == dst:
                    continue
                # Only emit relations whose endpoints are recognized entities;
                # this keeps the graph grounded and avoids dangling edges.
                if self._has_name(found, src) and self._has_name(found, dst):
                    relations.add((src, rel, dst))

        items: list[Entity | Relation] = [
            found[k] for k in sorted(found, key=lambda x: (x[0], x[1]))
        ]
        for src, rel, dst in sorted(relations):
            items.append(Relation(src_name=src, relation=rel, dst_name=dst))
        return items

    @staticmethod
    def _has_name(entities: dict[tuple[str, str], Entity], name: str) -> bool:
        return any(n == name for n, _t in entities)


__all__ = [
    "Entity",
    "Relation",
    "Extractor",
    "DeterministicFakeExtractor",
]
