from __future__ import annotations

import base64
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.mesh.identity import (  # noqa: E402
    generate_identity,
    node_id_from_public_key,
    sign_identity_record,
    verify_identity_record,
)
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402


def test_node_id_is_base32_uppercase_no_padding() -> None:
    ident = generate_identity(created_at="2026-12-23T00:00:00+00:00")
    node_id = ident.node_id
    assert isinstance(node_id, str)
    assert node_id  # non-empty
    assert "=" not in node_id
    assert node_id == node_id.upper()
    # base32 alphabet only
    allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567")
    assert set(node_id) <= allowed
    # SHA-256 digest (32 bytes) -> 52 base32 chars without padding
    assert len(node_id) == 52


def test_node_id_round_trip_stable_for_same_key() -> None:
    ident = generate_identity(created_at="2026-12-23T00:00:00+00:00")
    n1 = node_id_from_public_key(ident.public_key)
    n2 = node_id_from_public_key(ident.public_key_raw())
    assert n1 == ident.node_id
    assert n2 == ident.node_id

    # Same raw private seed -> same identity/node id.
    seed = ident.export_private_key_raw()
    ident2 = type(ident).from_private_key_raw(seed, created_at="2026-12-23T00:00:00+00:00")
    assert ident2.node_id == ident.node_id
    assert ident2.record.public_key == ident.record.public_key


def test_identity_record_round_trip_and_verify() -> None:
    ident = generate_identity(created_at="2026-12-23T00:00:00+00:00")
    data = ident.record.to_dict()
    verified = verify_identity_record(data)
    assert verified.node_id == ident.node_id
    assert verified.public_key == ident.record.public_key
    assert verified.created_at == "2026-12-23T00:00:00+00:00"
    assert verified.signature == ident.record.signature


def test_tampered_identity_record_rejected() -> None:
    ident = generate_identity(created_at="2026-12-23T00:00:00+00:00")
    data = ident.record.to_dict()

    # Tamper a field but keep signature -> must fail.
    tampered = dict(data)
    tampered["created_at"] = "2099-01-01T00:00:00+00:00"
    with pytest.raises(ValueError, match="signature"):
        verify_identity_record(tampered)

    # Tamper node_id to mismatch public key.
    bad_node = dict(data)
    bad_node["node_id"] = "A" * 52
    with pytest.raises(ValueError, match="node_id"):
        verify_identity_record(bad_node)

    # Tamper public key bytes.
    raw = base64.b64decode(data["public_key"])
    flipped = bytes([raw[0] ^ 0xFF]) + raw[1:]
    bad_pk = dict(data)
    bad_pk["public_key"] = base64.b64encode(flipped).decode("ascii")
    with pytest.raises(ValueError):
        verify_identity_record(bad_pk)


def test_identity_signature_is_bound_to_key() -> None:
    key1 = Ed25519PrivateKey.generate()
    key2 = Ed25519PrivateKey.generate()
    rec = sign_identity_record(key1, created_at="2026-12-23T00:00:00+00:00")
    # Re-signing payload with a different key should not validate as rec's key.
    # Verify uses the embedded public key, so swapping signature with key2's fails.
    payload = rec.payload()
    bad_sig = key2.sign(
        __import__("json").dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )
    bad = dict(rec.to_dict())
    bad["signature"] = base64.b64encode(bad_sig).decode("ascii")
    with pytest.raises(ValueError, match="signature"):
        verify_identity_record(bad)
