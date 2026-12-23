"""Blob transfer primitives for snapshot replication.

The transport is abstract: callers provide a BlobChannel that can fetch a blob by
its content hash. The receiver verifies integrity (sha256 and size) before
accepting data. No sockets / network code lives here.
"""

from __future__ import annotations

import hashlib
from typing import Protocol, runtime_checkable


class TransferError(RuntimeError):
    """Base transfer error."""


class HashMismatch(TransferError):
    """Raised when a received blob does not match its expected hash/size."""


class BlobNotFound(TransferError):
    """Raised when a channel cannot provide a requested blob."""


@runtime_checkable
class BlobChannel(Protocol):
    """Abstract blob source.

    Implementations may fetch locally, over a socket, or from a test double.
    """

    def request_blob(self, blob_hash: str) -> bytes:
        """Return the raw bytes for *blob_hash*.

        Implementations should raise BlobNotFound (or a descriptive error) when
        the blob is unavailable. Callers must still verify integrity.
        """


class InMemoryBlobChannel:
    """Simple in-memory channel backed by a hash->bytes mapping.

    Useful for tests and local composition. Keys are sha256 hex digests.
    """

    def __init__(self, blobs: dict[str, bytes] | None = None) -> None:
        self._blobs: dict[str, bytes] = dict(blobs or {})

    def put(self, content: bytes) -> str:
        """Store *content* and return its sha256."""
        digest = sha256_bytes(content)
        self._blobs[digest] = bytes(content)
        return digest

    def request_blob(self, blob_hash: str) -> bytes:
        try:
            return bytes(self._blobs[blob_hash])
        except KeyError as e:
            raise BlobNotFound(f"blob not found: {blob_hash}") from e

    def __contains__(self, blob_hash: object) -> bool:
        return blob_hash in self._blobs

    def __len__(self) -> int:
        return len(self._blobs)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def receive_blob(
    channel: BlobChannel,
    expected_hash: str,
    *,
    expected_size: int | None = None,
) -> bytes:
    """Fetch a blob from *channel* and verify its integrity.

    Verification is performed on receipt: sha256 must match *expected_hash*, and
    when *expected_size* is provided the byte length must also match. Raises
    HashMismatch on corruption/tampering/size mismatch.
    """
    data = channel.request_blob(expected_hash)
    if not isinstance(data, (bytes, bytearray)):
        raise TransferError(
            f"channel returned {type(data).__name__}, expected bytes for {expected_hash}"
        )
    data = bytes(data)

    if expected_size is not None and len(data) != expected_size:
        raise HashMismatch(
            f"size mismatch for {expected_hash}: expected {expected_size}, got {len(data)}"
        )

    actual = sha256_bytes(data)
    if actual != expected_hash:
        raise HashMismatch(
            f"hash mismatch for {expected_hash}: got {actual} (size {len(data)})"
        )
    return data


__all__ = [
    "BlobChannel",
    "BlobNotFound",
    "HashMismatch",
    "InMemoryBlobChannel",
    "TransferError",
    "receive_blob",
    "sha256_bytes",
]
