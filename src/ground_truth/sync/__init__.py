"""Snapshot sync primitives (manifest, transfer, atomic apply)."""

from .apply import ApplyError, ApplyVerificationError, apply_snapshot, read_last_good_manifest
from .manifest import (
    ArtifactEntry,
    FileEntry,
    Manifest,
    ManifestError,
    ManifestVerificationError,
    build_manifest,
    verify,
)
from .transfer import (
    BlobChannel,
    BlobNotFound,
    HashMismatch,
    InMemoryBlobChannel,
    TransferError,
    receive_blob,
)

__all__ = [
    "ApplyError",
    "ApplyVerificationError",
    "ArtifactEntry",
    "BlobChannel",
    "BlobNotFound",
    "FileEntry",
    "HashMismatch",
    "InMemoryBlobChannel",
    "Manifest",
    "ManifestError",
    "ManifestVerificationError",
    "TransferError",
    "apply_snapshot",
    "build_manifest",
    "read_last_good_manifest",
    "receive_blob",
    "verify",
]
