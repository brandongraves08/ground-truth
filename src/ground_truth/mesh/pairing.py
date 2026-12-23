"""Pairing primitives: tokens, QR payloads, fingerprint verification, scopes.

No TOFU: a peer is accepted only when the operator-visible fingerprint matches
the presented certificate/public-key fingerprint. This module is pure logic;
network transport/TLS wiring lives elsewhere.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .identity import node_id_from_public_key, public_key_from_raw, public_key_raw


# Per-node trust scopes. Default deny: nothing granted unless explicitly added.
SCOPES: frozenset[str] = frozenset(
    {
        "read-library",
        "receive-snapshot",
        "request-inference",
        "manage-services",
        "radio-status",
        "radio-control",
    }
)

# Backwards/explicit name used by the spec text.
DEFAULT_DENY: frozenset[str] = frozenset()


class Scope:
    READ_LIBRARY = "read-library"
    RECEIVE_SNAPSHOT = "receive-snapshot"
    REQUEST_INFERENCE = "request-inference"
    MANAGE_SERVICES = "manage-services"
    RADIO_STATUS = "radio-status"
    RADIO_CONTROL = "radio-control"

    ALL = SCOPES


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _parse_iso8601(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("timestamp must be a non-empty ISO-8601 string")
    s = value.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError as e:
        raise ValueError(f"invalid ISO-8601 timestamp: {value!r}") from e
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64u_decode(data: str) -> bytes:
    if not isinstance(data, str) or not data.strip():
        raise ValueError("expected non-empty base64url string")
    s = data.strip()
    pad = "=" * (-len(s) % 4)
    try:
        return base64.urlsafe_b64decode((s + pad).encode("ascii"))
    except Exception as e:
        raise ValueError("invalid base64url encoding") from e


def constant_time_compare(a: str | bytes, b: str | bytes) -> bool:
    """Constant-time comparison for fingerprints/tokens."""
    a_bytes = a.encode("utf-8") if isinstance(a, str) else bytes(a)
    b_bytes = b.encode("utf-8") if isinstance(b, str) else bytes(b)
    return hmac.compare_digest(a_bytes, b_bytes)


def _spki_der(public_key: Ed25519PublicKey) -> bytes:
    return public_key.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def compute_spki_fingerprint(public_key: Ed25519PublicKey | bytes | str) -> str:
    """Compute an operator-visible SPKI fingerprint for a public key.

    Format: lowercase hex SHA-256 over the SubjectPublicKeyInfo DER encoding.
    Accepts an Ed25519PublicKey, raw public key bytes, or base64 raw public key.
    """
    if isinstance(public_key, Ed25519PublicKey):
        pub = public_key
    elif isinstance(public_key, (bytes, bytearray)):
        raw = bytes(public_key)
        pub = public_key_from_raw(raw) if len(raw) == 32 else serialization.load_der_public_key(raw)
        if not isinstance(pub, Ed25519PublicKey):
            raise ValueError("unsupported public key type")
    elif isinstance(public_key, str):
        # Try base64 raw key first; fall back to base64 SPKI DER.
        try:
            raw = base64.b64decode(public_key.encode("ascii"), validate=True)
        except Exception as e:
            raise ValueError("invalid public key encoding") from e
        if len(raw) == 32:
            pub = public_key_from_raw(raw)
        else:
            loaded = serialization.load_der_public_key(raw)
            if not isinstance(loaded, Ed25519PublicKey):
                raise ValueError("unsupported public key type")
            pub = loaded
    else:
        raise ValueError("unsupported public key type")

    digest = hashlib.sha256(_spki_der(pub)).hexdigest()
    return digest


def format_fingerprint(fingerprint: str, *, group: int = 8) -> str:
    """Format a hex fingerprint for display (grouped, uppercase)."""
    s = "".join(ch for ch in fingerprint if ch.isalnum()).upper()
    if not s:
        raise ValueError("fingerprint must not be empty")
    return " ".join(s[i : i + group] for i in range(0, len(s), group))


def normalize_fingerprint(fingerprint: str) -> str:
    """Normalize a user-displayed fingerprint for comparison."""
    if not isinstance(fingerprint, str) or not fingerprint.strip():
        raise ValueError("fingerprint must be a non-empty string")
    return "".join(ch for ch in fingerprint.strip().lower() if ch.isalnum())


def verify_peer_fingerprint(
    presented_fingerprint: str,
    expected_public_key: Ed25519PublicKey | bytes | str,
) -> bool:
    """Return True only when the presented fingerprint matches the key.

    Uses constant-time comparison. This is the explicit operator confirmation
    check (no TOFU).
    """
    try:
        expected = compute_spki_fingerprint(expected_public_key)
        presented = normalize_fingerprint(presented_fingerprint)
    except Exception:
        return False
    return constant_time_compare(presented, expected)


@dataclass
class PairingToken:
    """A one-time pairing token with expiry."""

    token: str
    node_id: str
    expires_at: str
    used: bool = False

    def is_expired(self, *, now: datetime | None = None) -> bool:
        now_dt = now.astimezone(timezone.utc) if now else datetime.now(timezone.utc)
        return now_dt > _parse_iso8601(self.expires_at)

    def consume(self, presented: str, *, now: datetime | None = None) -> None:
        """Consume the token once. Raises ValueError on any failure."""
        if self.used:
            raise ValueError("pairing token has already been used")
        if self.is_expired(now=now):
            raise ValueError("pairing token is expired")
        if not constant_time_compare(self.token, presented):
            raise ValueError("pairing token does not match")
        self.used = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "expires_at": self.expires_at,
            "node_id": self.node_id,
            "token": self.token,
            "used": self.used,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PairingToken":
        try:
            return cls(
                token=str(data["token"]),
                node_id=str(data["node_id"]),
                expires_at=str(data["expires_at"]),
                used=bool(data.get("used", False)),
            )
        except KeyError as e:
            raise ValueError(f"pairing token missing field: {e.args[0]}") from e


def generate_pairing_token(
    node_id: str,
    *,
    ttl_seconds: int = 300,
    now: datetime | None = None,
    nbytes: int = 32,
) -> PairingToken:
    """Generate a single-use random pairing token."""
    if not isinstance(node_id, str) or not node_id.strip():
        raise ValueError("node_id must be a non-empty string")
    if not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool) or ttl_seconds <= 0:
        raise ValueError("ttl_seconds must be a positive integer")
    if not isinstance(nbytes, int) or isinstance(nbytes, bool) or nbytes < 16:
        raise ValueError("nbytes must be an integer >= 16")
    now_dt = now.astimezone(timezone.utc) if now else datetime.now(timezone.utc)
    expires = now_dt.timestamp() + ttl_seconds
    expires_at = datetime.fromtimestamp(expires, tz=timezone.utc).replace(microsecond=0).isoformat()
    token = _b64u_encode(secrets.token_bytes(nbytes))
    return PairingToken(token=token, node_id=node_id.strip(), expires_at=expires_at, used=False)


# ---- QR payload (URL form) ------------------------------------------------

QR_SCHEME = "groundtruth"
QR_HOST = "pair"


def encode_qr_payload(
    *,
    address: str,
    node_id: str,
    token: str,
    fingerprint: str | None = None,
    protocol_version: str = "0",
) -> str:
    """Encode a QR pairing payload.

    Format: groundtruth://pair?address=...&node_id=...&token=...&v=...
    The fingerprint field is optional (when present it binds the operator-visible
    SPKI fingerprint into the QR content).
    """
    if not isinstance(address, str) or not address.strip():
        raise ValueError("address must be a non-empty string")
    if not isinstance(node_id, str) or not node_id.strip():
        raise ValueError("node_id must be a non-empty string")
    if not isinstance(token, str) or not token.strip():
        raise ValueError("token must be a non-empty string")
    if not isinstance(protocol_version, str) or not protocol_version.strip():
        raise ValueError("protocol_version must be a non-empty string")

    query: dict[str, str] = {
        "address": address.strip(),
        "node_id": node_id.strip(),
        "token": token.strip(),
        "v": protocol_version.strip(),
    }
    if fingerprint is not None:
        query["fp"] = normalize_fingerprint(fingerprint)
    return urlunsplit((QR_SCHEME, QR_HOST, "", urlencode(query), ""))


def decode_qr_payload(payload: str) -> dict[str, str]:
    """Decode and validate a QR pairing payload.

    Rejects malformed payloads. Returns a dict with address, node_id, token,
    protocol_version and optional fingerprint.
    """
    if not isinstance(payload, str) or not payload.strip():
        raise ValueError("QR payload must be a non-empty string")
    try:
        parts = urlsplit(payload.strip())
    except Exception as e:
        raise ValueError("malformed QR payload") from e

    if parts.scheme != QR_SCHEME or parts.netloc != QR_HOST:
        raise ValueError("QR payload has invalid scheme/host")
    if parts.path not in ("", "/"):
        raise ValueError("QR payload has invalid path")

    qs = parse_qs(parts.query, keep_blank_values=False)
    def _one(name: str, *, required: bool = True) -> str | None:
        vals = qs.get(name)
        if not vals:
            if required:
                raise ValueError(f"QR payload missing field: {name}")
            return None
        if len(vals) != 1 or not vals[0].strip():
            raise ValueError(f"QR payload has invalid field: {name}")
        return vals[0].strip()

    address = _one("address")
    node_id = _one("node_id")
    token = _one("token")
    version = _one("v")
    fp = _one("fp", required=False)

    # Reject unknown fields to keep the format tight.
    allowed = {"address", "node_id", "token", "v", "fp"}
    unknown = sorted(set(qs.keys()) - allowed)
    if unknown:
        raise ValueError(f"QR payload has unknown fields: {unknown}")

    result = {
        "address": address,  # type: ignore[dict-item]
        "node_id": node_id,  # type: ignore[dict-item]
        "token": token,  # type: ignore[dict-item]
        "protocol_version": version,  # type: ignore[dict-item]
    }
    if fp is not None:
        result["fingerprint"] = normalize_fingerprint(fp)
    return result


# ---- Per-peer scope grants ------------------------------------------------

@dataclass
class PeerGrant:
    node_id: str
    fingerprint: str
    scopes: set[str] = field(default_factory=set)
    granted_at: str = field(default_factory=_utc_now_iso)
    last_seen: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "fingerprint": self.fingerprint,
            "granted_at": self.granted_at,
            "last_seen": self.last_seen,
            "node_id": self.node_id,
            "scopes": sorted(self.scopes),
        }


class PeerGrantStore:
    """In-memory per-peer scope grant store (default deny).

    This is the pure policy core; persistence is a higher layer concern.
    Revocation is local and immediate (delete the peer entry).
    """

    def __init__(self) -> None:
        self._peers: dict[str, PeerGrant] = {}

    def _normalize_scope(self, scope: str) -> str:
        if not isinstance(scope, str) or not scope.strip():
            raise ValueError("scope must be a non-empty string")
        normalized = scope.strip()
        if normalized not in SCOPES:
            raise ValueError(f"unknown scope: {normalized}")
        return normalized

    def accept_peer(
        self,
        *,
        node_id: str,
        public_key: Ed25519PublicKey | bytes | str,
        presented_fingerprint: str,
        now: datetime | None = None,
    ) -> PeerGrant:
        """Accept a peer only if the operator-visible fingerprint matches.

        No TOFU: mismatch is rejected. Accepted peers start with no scopes
        (default deny).
        """
        if not isinstance(node_id, str) or not node_id.strip():
            raise ValueError("node_id must be a non-empty string")
        if not verify_peer_fingerprint(presented_fingerprint, public_key):
            raise ValueError("peer fingerprint does not match; pairing rejected")

        # Bind node_id to the key as well (defense in depth).
        if isinstance(public_key, Ed25519PublicKey):
            pub = public_key
        elif isinstance(public_key, (bytes, bytearray)):
            raw = bytes(public_key)
            pub = public_key_from_raw(raw) if len(raw) == 32 else serialization.load_der_public_key(raw)
            if not isinstance(pub, Ed25519PublicKey):
                raise ValueError("unsupported public key type")
        else:
            # str: base64 raw or SPKI DER
            try:
                raw = base64.b64decode(public_key.encode("ascii"), validate=True)
            except Exception as e:
                raise ValueError("invalid public key encoding") from e
            if len(raw) == 32:
                pub = public_key_from_raw(raw)
            else:
                loaded = serialization.load_der_public_key(raw)
                if not isinstance(loaded, Ed25519PublicKey):
                    raise ValueError("unsupported public key type")
                pub = loaded

        expected_node_id = node_id_from_public_key(pub)
        if node_id.strip() != expected_node_id:
            raise ValueError("node_id does not match public key")

        fingerprint = compute_spki_fingerprint(pub)
        now_dt = now.astimezone(timezone.utc) if now else datetime.now(timezone.utc)
        grant = PeerGrant(
            node_id=expected_node_id,
            fingerprint=fingerprint,
            scopes=set(),
            granted_at=now_dt.replace(microsecond=0).isoformat(),
            last_seen=None,
        )
        self._peers[expected_node_id] = grant
        return grant

    def get(self, node_id: str) -> PeerGrant | None:
        return self._peers.get(node_id)

    def is_paired(self, node_id: str) -> bool:
        return node_id in self._peers

    def grant(self, node_id: str, scope: str) -> None:
        peer = self._peers.get(node_id)
        if peer is None:
            raise ValueError("unknown peer")
        peer.scopes.add(self._normalize_scope(scope))

    def revoke_scope(self, node_id: str, scope: str) -> None:
        peer = self._peers.get(node_id)
        if peer is None:
            raise ValueError("unknown peer")
        peer.scopes.discard(self._normalize_scope(scope))

    def revoke_peer(self, node_id: str) -> None:
        """Immediate local revocation: remove the peer entirely."""
        self._peers.pop(node_id, None)

    def scopes_for(self, node_id: str) -> set[str]:
        peer = self._peers.get(node_id)
        if peer is None:
            return set()
        return set(peer.scopes)

    def is_allowed(self, node_id: str, scope: str) -> bool:
        """Default deny: only explicitly granted scopes are allowed."""
        peer = self._peers.get(node_id)
        if peer is None:
            return False
        normalized = self._normalize_scope(scope)
        return normalized in peer.scopes


__all__ = [
    "DEFAULT_DENY",
    "PeerGrant",
    "PeerGrantStore",
    "PairingToken",
    "QR_HOST",
    "QR_SCHEME",
    "SCOPES",
    "Scope",
    "compute_spki_fingerprint",
    "constant_time_compare",
    "decode_qr_payload",
    "encode_qr_payload",
    "format_fingerprint",
    "generate_pairing_token",
    "normalize_fingerprint",
    "verify_peer_fingerprint",
]
