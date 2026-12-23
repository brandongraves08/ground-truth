from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.mesh.identity import generate_identity  # noqa: E402
from ground_truth.mesh.pairing import (  # noqa: E402
    PeerGrantStore,
    Scope,
    compute_spki_fingerprint,
    constant_time_compare,
    decode_qr_payload,
    encode_qr_payload,
    generate_pairing_token,
    verify_peer_fingerprint,
)


def test_pairing_token_single_use_and_expiry() -> None:
    ident = generate_identity(created_at="2026-12-23T00:00:00+00:00")
    now = datetime(2026, 12, 23, 0, 0, 0, tzinfo=timezone.utc)
    tok = generate_pairing_token(ident.node_id, ttl_seconds=60, now=now)
    assert tok.node_id == ident.node_id
    assert not tok.used
    assert not tok.is_expired(now=now + timedelta(seconds=59))

    # Single use: first consume ok, second fails.
    tok.consume(tok.token, now=now + timedelta(seconds=10))
    assert tok.used
    with pytest.raises(ValueError, match="already been used"):
        tok.consume(tok.token, now=now + timedelta(seconds=11))

    # Expired token rejected.
    expired = generate_pairing_token(ident.node_id, ttl_seconds=30, now=now)
    with pytest.raises(ValueError, match="expired"):
        expired.consume(expired.token, now=now + timedelta(seconds=31))

    # Wrong token rejected.
    other = generate_pairing_token(ident.node_id, ttl_seconds=60, now=now)
    with pytest.raises(ValueError, match="does not match"):
        other.consume("wrong-token", now=now + timedelta(seconds=1))
    assert other.used is False


def test_qr_payload_round_trip_and_malformed_rejection() -> None:
    ident = generate_identity(created_at="2026-12-23T00:00:00+00:00")
    fp = compute_spki_fingerprint(ident.public_key)
    payload = encode_qr_payload(
        address="http://192.168.1.20:8787",
        node_id=ident.node_id,
        token="tok-abc123",
        fingerprint=fp,
        protocol_version="0",
    )
    decoded = decode_qr_payload(payload)
    assert decoded["address"] == "http://192.168.1.20:8787"
    assert decoded["node_id"] == ident.node_id
    assert decoded["token"] == "tok-abc123"
    assert decoded["protocol_version"] == "0"
    assert decoded["fingerprint"] == fp

    # Malformed / unsafe cases.
    with pytest.raises(ValueError):
        decode_qr_payload("")
    with pytest.raises(ValueError):
        decode_qr_payload("https://pair?node_id=x&token=y&address=z&v=0")  # wrong scheme
    with pytest.raises(ValueError):
        decode_qr_payload("groundtruth://wrong?node_id=x&token=y&address=z&v=0")
    with pytest.raises(ValueError):
        decode_qr_payload("groundtruth://pair?node_id=x&token=y&v=0")  # missing address
    with pytest.raises(ValueError):
        decode_qr_payload("groundtruth://pair?address=a&node_id=x&token=y&v=0&extra=1")


def test_fingerprint_mismatch_rejected_and_constant_compare() -> None:
    a = generate_identity(created_at="2026-12-23T00:00:00+00:00")
    b = generate_identity(created_at="2026-12-23T00:00:00+00:00")
    fp_a = compute_spki_fingerprint(a.public_key)
    fp_b = compute_spki_fingerprint(b.public_key)
    assert fp_a != fp_b
    assert verify_peer_fingerprint(fp_a, a.public_key) is True
    assert verify_peer_fingerprint(fp_a, b.public_key) is False
    # constant_time_compare is used for equality semantics (returns bool).
    assert constant_time_compare(fp_a, fp_a) is True
    assert constant_time_compare(fp_a, fp_b) is False


def test_scope_grants_default_deny_grant_revoke() -> None:
    server = generate_identity(created_at="2026-12-23T00:00:00+00:00")
    phone = generate_identity(created_at="2026-12-23T00:00:00+00:00")
    store = PeerGrantStore()

    fp = compute_spki_fingerprint(phone.public_key)
    # Mismatch is rejected (no TOFU).
    with pytest.raises(ValueError, match="fingerprint does not match"):
        store.accept_peer(
            node_id=phone.node_id,
            public_key=phone.public_key,
            presented_fingerprint="00" * 32,
        )
    assert store.is_paired(phone.node_id) is False

    # Correct fingerprint accepted.
    peer = store.accept_peer(
        node_id=phone.node_id,
        public_key=phone.public_key,
        presented_fingerprint=fp,
    )
    assert peer.node_id == phone.node_id
    assert store.is_paired(phone.node_id) is True

    # Default deny.
    assert store.is_allowed(phone.node_id, Scope.READ_LIBRARY) is False
    assert store.is_allowed(phone.node_id, Scope.RADIO_CONTROL) is False
    assert store.scopes_for(phone.node_id) == set()

    # Grant and revoke.
    store.grant(phone.node_id, Scope.READ_LIBRARY)
    store.grant(phone.node_id, Scope.RADIO_STATUS)
    assert store.is_allowed(phone.node_id, Scope.READ_LIBRARY) is True
    assert store.is_allowed(phone.node_id, Scope.RADIO_STATUS) is True
    assert store.is_allowed(phone.node_id, Scope.REQUEST_INFERENCE) is False

    store.revoke_scope(phone.node_id, Scope.READ_LIBRARY)
    assert store.is_allowed(phone.node_id, Scope.READ_LIBRARY) is False
    assert store.is_allowed(phone.node_id, Scope.RADIO_STATUS) is True

    # Immediate local revocation removes all access.
    store.revoke_peer(phone.node_id)
    assert store.is_paired(phone.node_id) is False
    assert store.is_allowed(phone.node_id, Scope.RADIO_STATUS) is False

    # Unknown scope rejected.
    store.accept_peer(
        node_id=phone.node_id,
        public_key=phone.public_key,
        presented_fingerprint=fp,
    )
    with pytest.raises(ValueError, match="unknown scope"):
        store.grant(phone.node_id, "admin")
    # server identity unused except to show distinct identities exist
    assert server.node_id != phone.node_id
