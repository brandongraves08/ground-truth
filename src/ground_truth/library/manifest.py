"""Document manifest / citation helpers."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp (seconds precision)."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass(slots=True)
class Manifest:
    """Metadata describing an imported document."""

    path: str
    sha256: str
    title: Optional[str] = None
    source_url: Optional[str] = None
    license: Optional[str] = None
    added_at: Optional[str] = None

    @classmethod
    def from_path(
        cls,
        path: str | Path,
        sha256: str,
        *,
        title: Optional[str] = None,
        source_url: Optional[str] = None,
        license: Optional[str] = None,
        added_at: Optional[str] = None,
    ) -> "Manifest":
        p = Path(path)
        return cls(
            path=str(p),
            sha256=sha256,
            title=title if title is not None else p.stem,
            source_url=source_url,
            license=license,
            added_at=added_at or utc_now_iso(),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class Citation:
    """A display-ready citation pointing at a chunk in a document."""

    document_id: int
    title: Optional[str]
    path: str
    page: Optional[int]
    section: Optional[str]
    chunk_id: int

    def label(self) -> str:
        """Human-friendly citation label."""
        parts: list[str] = []
        parts.append(self.title or Path(self.path).name)
        if self.page is not None:
            parts.append(f"p. {self.page}")
        if self.section:
            parts.append(f"§ {self.section}")
        parts.append(f"chunk {self.chunk_id}")
        return ", ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["label"] = self.label()
        return data


__all__ = ["Manifest", "Citation", "utc_now_iso"]
