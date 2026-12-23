"""Node identity: Ed25519 keypair, node id, signed identity records.

The node id is derived as base32 (no padding, uppercase) of SHA-256 over the
raw Ed25519 public key bytes. The private key is generated on first run and
is intended to live in platform-protected storage; this module only handles
the crypto primitives and record format.
"""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives import serialization


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _b64e(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _b64d(data: str) -> bytes:
    if not isinstance(data, str) or not data:
        raise ValueError("expected non-empty base64 string")
    try:
        return base64.b64decode(data.encode("ascii"), validate=True)
    except Exception as e:
        raise ValueError("invalid base64 encoding") from e


def _canonical_json(payload: Mapping[str, Any]) -> bytes:
    """Canonical JSON encoding used for signing."""
    return json.dumps(
        dict(payload),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def public_key_raw(public_key: Ed25519PublicKey) -> bytes:
    return public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )


def public_key_from_raw(raw: bytes) -> Ed25519PublicKey:
    if not isinstance(raw, (bytes, bytearray)) or len(raw) != 32:
        raise ValueError("Ed25519 public key must be 32 raw bytes")
    return Ed25519PublicKey.from_public_bytes(bytes(raw))


def node_id_from_public_key(public_key: Ed25519PublicKey | bytes) -> str:
    """Return the node id for a public key.

    node_id = base32 (no padding, uppercase) of SHA-256 over the raw public key
    bytes.
    """
    raw = (
        public_key_raw(public_key)
        if isinstance(public_key, Ed25519PublicKey)
        else bytes(public_key)
    )
    if len(raw) != 32:
        raise ValueError("Ed25519 public key must be 32 raw bytes")
    digest = hashlib.sha256(raw).digest()
    return base64.b32encode(digest).decode("ascii").rstrip("=").upper()


def _identity_payload(node_id: str, public_key_b64: str, created_at: str) -> dict[str, str]:
    return {
        "created_at": created_at,
        "node_id": node_id,
        "public_key": public_key_b64,
    }


@dataclass(frozen=True)
class IdentityRecord:
    """A signed node identity record."""

    node_id: str
    public_key: str  # base64 raw Ed25519 public key
    created_at: str  # ISO-8601 UTC timestamp
    signature: str  # base64 Ed25519 signature over the canonical payload

    def payload(self) -> dict[str, str]:
        return _identity_payload(self.node_id, self.public_key, self.created_at)

    def to_dict(self) -> dict[str, str]:
        data = self.payload()
        data["signature"] = self.signature
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "IdentityRecord":
        try:
            node_id = data["node_id"]
            public_key = data["public_key"]
            created_at = data["created_at"]
            signature = data["signature"]
        except Exception as e:
            raise ValueError("identity record missing required field") from e
        if not all(isinstance(v, str) and v for v in (node_id, public_key, created_at, signature)):
            raise ValueError("identity record fields must be non-empty strings")
        return cls(
            node_id=node_id,
            public_key=public_key,
            created_at=created_at,
            signature=signature,
        )


@dataclass(frozen=True)
class NodeIdentity:
    """Local node identity (private key + signed public record)."""

    private_key: Ed25519PrivateKey
    record: IdentityRecord

    @property
    def node_id(self) -> str:
        return self.record.node_id

    @property
    def public_key(self) -> Ed25519PublicKey:
        return self.private_key.public_key()

    def public_key_raw(self) -> bytes:
        return public_key_raw(self.public_key)

    def sign(self, message: bytes) -> bytes:
        if not isinstance(message, (bytes, bytearray)):
            raise TypeError("message must be bytes")
        return self.private_key.sign(bytes(message))

    def export_private_key_raw(self) -> bytes:
        """Export the raw 32-byte private key seed (for protected storage)."""
        return self.private_key.private_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PrivateFormat.Raw,
            encryption_algorithm=serialization.NoEncryption(),
        )

    @classmethod
    def from_private_key_raw(
        cls,
        raw_private_key: bytes,
        *,
        created_at: str | None = None,
    ) -> "NodeIdentity":
        if not isinstance(raw_private_key, (bytes, bytearray)) or len(raw_private_key) != 32:
            raise ValueError("Ed25519 private key must be 32 raw bytes")
        private_key = Ed25519PrivateKey.from_private_bytes(bytes(raw_private_key))
        record = sign_identity_record(private_key, created_at=created_at)
        return cls(private_key=private_key, record=record)


def sign_identity_record(
    private_key: Ed25519PrivateKey,
    *,
    created_at: str | None = None,
) -> IdentityRecord:
    """Create a signed identity record for a private key."""
    created = _utc_now_iso() if created_at is None else created_at
    if not isinstance(created, str) or not created.strip():
        raise ValueError("created_at must be a non-empty string")
    pub = private_key.public_key()
    raw_pub = public_key_raw(pub)
    node_id = node_id_from_public_key(raw_pub)
    pub_b64 = _b64e(raw_pub)
    payload = _identity_payload(node_id, pub_b64, created)
    signature = private_key.sign(_canonical_json(payload))
    return IdentityRecord(
        node_id=node_id,
        public_key=pub_b64,
        created_at=created,
        signature=_b64e(signature),
    )


def verify_identity_record(record: IdentityRecord | Mapping[str, Any]) -> IdentityRecord:
    """Verify an identity record's signature and node-id binding.

    Returns the normalized IdentityRecord on success. Raises ValueError on any
    malformed or tampered record.
    """
    rec = record if isinstance(record, IdentityRecord) else IdentityRecord.from_dict(record)

    try:
        raw_pub = _b64d(rec.public_key)
    except ValueError as e:
        raise ValueError("identity record has invalid public key encoding") from e
    try:
        pub = public_key_from_raw(raw_pub)
    except ValueError as e:
        raise ValueError("identity record has invalid public key") from e

    expected_node_id = node_id_from_public_key(raw_pub)
    if rec.node_id != expected_node_id:
        raise ValueError("identity record node_id does not match public key")

    try:
        signature = _b64d(rec.signature)
    except ValueError as e:
        raise ValueError("identity record has invalid signature encoding") from e

    try:
        pub.verify(signature, _canonical_json(rec.payload()))
    except InvalidSignature as e:
        raise ValueError("identity record signature is invalid") from e

    return rec


def generate_identity(*, created_at: str | None = None) -> NodeIdentity:
    """Generate a new Ed25519 node identity."""
    private_key = Ed25519PrivateKey.generate()
    record = sign_identity_record(private_key, created_at=created_at)
    return NodeIdentity(private_key=private_key, record=record)


__all__ = [
    "IdentityRecord",
    "NodeIdentity",
    "generate_identity",
    "node_id_from_public_key",
    "public_key_from_raw",
    "public_key_raw",
    "sign_identity_record",
    "verify_identity_record",
]
