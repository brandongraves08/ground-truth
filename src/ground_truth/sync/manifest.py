"""Deterministic snapshot manifests for Ground Truth library replication.

A manifest describes a content-addressed snapshot: file entries (relative path,
sha256, size) plus derived index/KG artifacts tagged with the source-set hash
and pipeline version. The manifest itself carries a manifest-level hash over its
canonical content so tampering is detectable.

Serialization is JSON with an explicit schema version.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

SCHEMA_VERSION = 1
DEFAULT_PIPELINE_VERSION = "1"
ARTIFACT_ROOTS = {"index", "kg", "artifacts"}


class ManifestError(ValueError):
    """Base error for manifest parsing/validation."""


class ManifestVerificationError(ManifestError):
    """Raised when a manifest fails hash verification."""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _canonical_json(obj: Any) -> str:
    """Stable JSON encoding used for hashing/signing comparisons."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _normalize_relpath(path: str | Path) -> str:
    # Store paths as POSIX-style relative paths for cross-platform determinism.
    p = Path(path)
    if p.is_absolute():
        raise ManifestError(f"manifest paths must be relative: {path!r}")
    parts: list[str] = []
    for part in p.parts:
        if part in {"", "."}:
            continue
        if part == "..":
            raise ManifestError(f"manifest paths must not escape root: {path!r}")
        parts.append(part)
    if not parts:
        raise ManifestError(f"manifest path is empty: {path!r}")
    return "/".join(parts)


def _is_artifact_path(relpath: str) -> bool:
    first = relpath.split("/", 1)[0]
    return first in ARTIFACT_ROOTS


@dataclass(frozen=True, slots=True)
class FileEntry:
    """A content-addressed file in a snapshot."""

    path: str
    sha256: str
    size: int

    def __post_init__(self) -> None:
        normalized = _normalize_relpath(self.path)
        if normalized != self.path:
            # Frozen dataclass: use object.__setattr__ for normalization.
            object.__setattr__(self, "path", normalized)
        if len(self.sha256) != 64 or any(c not in "0123456789abcdef" for c in self.sha256):
            raise ManifestError(f"invalid sha256 for {self.path!r}: {self.sha256!r}")
        if not isinstance(self.size, int) or self.size < 0:
            raise ManifestError(f"invalid size for {self.path!r}: {self.size!r}")

    def to_dict(self) -> dict[str, Any]:
        return {"path": self.path, "sha256": self.sha256, "size": self.size}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "FileEntry":
        try:
            return cls(
                path=str(data["path"]),
                sha256=str(data["sha256"]),
                size=int(data["size"]),
            )
        except KeyError as e:
            raise ManifestError(f"file entry missing field: {e.args[0]}") from e
        except (TypeError, ValueError) as e:
            raise ManifestError(f"invalid file entry: {e}") from e


@dataclass(frozen=True, slots=True)
class ArtifactEntry(FileEntry):
    """A derived artifact tagged with source-set hash and pipeline version."""

    source_set_hash: str = ""
    pipeline_version: str = ""

    def __post_init__(self) -> None:
        FileEntry.__post_init__(self)
        if len(self.source_set_hash) != 64 or any(
            c not in "0123456789abcdef" for c in self.source_set_hash
        ):
            raise ManifestError(
                f"invalid source_set_hash for {self.path!r}: {self.source_set_hash!r}"
            )
        if not self.pipeline_version:
            raise ManifestError(f"missing pipeline_version for artifact {self.path!r}")

    def to_dict(self) -> dict[str, Any]:
        data = super().to_dict()
        data["source_set_hash"] = self.source_set_hash
        data["pipeline_version"] = self.pipeline_version
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ArtifactEntry":
        try:
            return cls(
                path=str(data["path"]),
                sha256=str(data["sha256"]),
                size=int(data["size"]),
                source_set_hash=str(data["source_set_hash"]),
                pipeline_version=str(data["pipeline_version"]),
            )
        except KeyError as e:
            raise ManifestError(f"artifact entry missing field: {e.args[0]}") from e
        except (TypeError, ValueError) as e:
            raise ManifestError(f"invalid artifact entry: {e}") from e


@dataclass(frozen=True, slots=True)
class Manifest:
    """A deterministic, verifiable snapshot manifest."""

    schema_version: int
    files: tuple[FileEntry, ...]
    artifacts: tuple[ArtifactEntry, ...]
    source_set_hash: str
    manifest_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_set_hash": self.source_set_hash,
            "files": [e.to_dict() for e in self.files],
            "artifacts": [e.to_dict() for e in self.artifacts],
            "manifest_hash": self.manifest_hash,
        }

    def to_json(self, *, indent: int | None = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, sort_keys=True, ensure_ascii=False) + "\n"

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Manifest":
        try:
            schema_version = int(data["schema_version"])
            source_set_hash = str(data["source_set_hash"])
            files_raw = data["files"]
            artifacts_raw = data["artifacts"]
            manifest_hash = str(data["manifest_hash"])
        except KeyError as e:
            raise ManifestError(f"manifest missing field: {e.args[0]}") from e
        except (TypeError, ValueError) as e:
            raise ManifestError(f"invalid manifest: {e}") from e

        if schema_version != SCHEMA_VERSION:
            raise ManifestError(
                f"unsupported manifest schema_version {schema_version!r}; expected {SCHEMA_VERSION}"
            )
        if not isinstance(files_raw, list) or not isinstance(artifacts_raw, list):
            raise ManifestError("manifest files/artifacts must be lists")

        files = tuple(FileEntry.from_dict(item) for item in files_raw)
        artifacts = tuple(ArtifactEntry.from_dict(item) for item in artifacts_raw)
        manifest = cls(
            schema_version=schema_version,
            files=files,
            artifacts=artifacts,
            source_set_hash=source_set_hash,
            manifest_hash=manifest_hash,
        )
        _validate_ordering(manifest)
        return manifest

    @classmethod
    def from_json(cls, text: str) -> "Manifest":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise ManifestError(f"invalid manifest JSON: {e}") from e
        if not isinstance(data, dict):
            raise ManifestError("manifest JSON must be an object")
        return cls.from_dict(data)


def _validate_ordering(manifest: Manifest) -> None:
    file_paths = [e.path for e in manifest.files]
    if file_paths != sorted(file_paths):
        raise ManifestError("manifest file entries must be sorted by path")
    if len(file_paths) != len(set(file_paths)):
        raise ManifestError("manifest file entries contain duplicate paths")
    artifact_paths = [e.path for e in manifest.artifacts]
    if artifact_paths != sorted(artifact_paths):
        raise ManifestError("manifest artifact entries must be sorted by path")
    if len(artifact_paths) != len(set(artifact_paths)):
        raise ManifestError("manifest artifact entries contain duplicate paths")
    overlap = set(file_paths) & set(artifact_paths)
    if overlap:
        raise ManifestError(f"manifest has overlapping file/artifact paths: {sorted(overlap)!r}")


def compute_source_set_hash(files: Iterable[FileEntry | Mapping[str, Any]]) -> str:
    """Hash the canonical file-entry list (the source set)."""
    items: list[dict[str, Any]] = []
    for entry in files:
        if isinstance(entry, FileEntry):
            items.append(entry.to_dict())
        else:
            items.append(FileEntry.from_dict(entry).to_dict())
    items.sort(key=lambda item: item["path"])
    return _sha256_bytes(_canonical_json(items).encode("utf-8"))


def compute_manifest_hash(
    *,
    schema_version: int,
    source_set_hash: str,
    files: Iterable[FileEntry],
    artifacts: Iterable[ArtifactEntry],
) -> str:
    """Compute the manifest-level hash over canonical content."""
    payload = {
        "schema_version": schema_version,
        "source_set_hash": source_set_hash,
        "files": [e.to_dict() for e in files],
        "artifacts": [e.to_dict() for e in artifacts],
    }
    return _sha256_bytes(_canonical_json(payload).encode("utf-8"))


def build_manifest(
    library_root: Path,
    *,
    pipeline_version: str = DEFAULT_PIPELINE_VERSION,
) -> Manifest:
    """Build a deterministic manifest by scanning *library_root*.

    All regular files under *library_root* are included. Files under artifact
    roots (``index/``, ``kg/``, ``artifacts/``) are recorded as derived
    artifacts tagged with the source-set hash and pipeline version; everything
    else is recorded as a source file entry.
    """
    root = Path(library_root)
    if not root.exists():
        raise ManifestError(f"library root does not exist: {root}")
    if not root.is_dir():
        raise ManifestError(f"library root is not a directory: {root}")

    files: list[FileEntry] = []
    artifact_paths: list[tuple[str, Path, str, int]] = []  # (rel, abs, sha, size)

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        # Skip internal/scratch files that should never replicate.
        rel = path.relative_to(root).as_posix()
        if "/." in f"/{rel}" or rel.startswith("."):
            # Ignore hidden files/dirs (.DS_Store, .git, etc.).
            continue
        sha = _sha256_file(path)
        size = path.stat().st_size
        if _is_artifact_path(rel):
            artifact_paths.append((rel, path, sha, size))
        else:
            files.append(FileEntry(path=rel, sha256=sha, size=size))

    files.sort(key=lambda e: e.path)
    source_set_hash = compute_source_set_hash(files)

    artifacts = [
        ArtifactEntry(
            path=rel,
            sha256=sha,
            size=size,
            source_set_hash=source_set_hash,
            pipeline_version=pipeline_version,
        )
        for rel, _abs, sha, size in sorted(artifact_paths, key=lambda item: item[0])
    ]

    manifest_hash = compute_manifest_hash(
        schema_version=SCHEMA_VERSION,
        source_set_hash=source_set_hash,
        files=files,
        artifacts=artifacts,
    )
    manifest = Manifest(
        schema_version=SCHEMA_VERSION,
        files=tuple(files),
        artifacts=tuple(artifacts),
        source_set_hash=source_set_hash,
        manifest_hash=manifest_hash,
    )
    _validate_ordering(manifest)
    return manifest


def verify(manifest: Manifest) -> None:
    """Recompute and validate a manifest's integrity.

    Raises ManifestVerificationError on any mismatch.
    """
    _validate_ordering(manifest)

    expected_source_hash = compute_source_set_hash(manifest.files)
    if manifest.source_set_hash != expected_source_hash:
        raise ManifestVerificationError(
            "source_set_hash mismatch: "
            f"expected {expected_source_hash}, got {manifest.source_set_hash}"
        )

    for artifact in manifest.artifacts:
        if artifact.source_set_hash != manifest.source_set_hash:
            raise ManifestVerificationError(
                f"artifact {artifact.path!r} source_set_hash does not match manifest source_set_hash"
            )
        if not artifact.pipeline_version:
            raise ManifestVerificationError(
                f"artifact {artifact.path!r} missing pipeline_version"
            )

    expected_manifest_hash = compute_manifest_hash(
        schema_version=manifest.schema_version,
        source_set_hash=manifest.source_set_hash,
        files=manifest.files,
        artifacts=manifest.artifacts,
    )
    if manifest.manifest_hash != expected_manifest_hash:
        raise ManifestVerificationError(
            "manifest_hash mismatch: "
            f"expected {expected_manifest_hash}, got {manifest.manifest_hash}"
        )


__all__ = [
    "ARTIFACT_ROOTS",
    "ArtifactEntry",
    "DEFAULT_PIPELINE_VERSION",
    "FileEntry",
    "Manifest",
    "ManifestError",
    "ManifestVerificationError",
    "SCHEMA_VERSION",
    "build_manifest",
    "compute_manifest_hash",
    "compute_source_set_hash",
    "verify",
]
