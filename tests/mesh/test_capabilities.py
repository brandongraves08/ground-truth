from __future__ import annotations

import base64
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.mesh.capabilities import (  # noqa: E402
    CapabilityRecord,
    ModelAdvertisement,
    derive_roles,
    sign_capability_record,
    verify_capability_record,
)
from ground_truth.mesh.identity import generate_identity  # noqa: E402


def _sample_record(node_id: str, **overrides) -> CapabilityRecord:
    base = dict(
        node_id=node_id,
        protocol_version="0",
        platform="linux",
        arch="x86_64",
        free_storage=1024 * 1024,
        models=(ModelAdvertisement(name="llama-3.2-1b", size_class="1B", runtime="llama.cpp"),),
        services=("library", "inference"),
        radios=(),
        power_state="mains",
        issued_at="2026-12-23T00:00:00+00:00",
        ttl_seconds=300,
    )
    base.update(overrides)
    return CapabilityRecord(**base)


def test_capability_record_sign_verify_round_trip() -> None:
    ident = generate_identity(created_at="2026-12-23T00:00:00+00:00")
    rec = _sample_record(ident.node_id)
    signed = sign_capability_record(ident.private_key, rec)
    assert signed.signature

    verified = verify_capability_record(
        signed.to_dict(),
        ident.public_key,
        now=datetime(2026, 12, 23, 0, 1, 0, tzinfo=timezone.utc),
    )
    assert verified.node_id == ident.node_id
    assert verified.services == ("library", "inference")
    assert verified.models[0].name == "llama-3.2-1b"


def test_capability_record_rejects_tamper() -> None:
    ident = generate_identity(created_at="2026-12-23T00:00:00+00:00")
    signed = sign_capability_record(ident.private_key, _sample_record(ident.node_id))
    bad = signed.to_dict()
    bad["services"] = ["library", "inference", "source-sync"]  # tampered
    with pytest.raises(ValueError, match="signature"):
        verify_capability_record(
            bad,
            ident.public_key,
            now=datetime(2026, 12, 23, 0, 0, 10, tzinfo=timezone.utc),
        )

    # Tamper signature bytes directly.
    bad2 = signed.to_dict()
    raw = base64.b64decode(bad2["signature"])
    bad2["signature"] = base64.b64encode(bytes([raw[0] ^ 1]) + raw[1:]).decode("ascii")
    with pytest.raises(ValueError, match="signature"):
        verify_capability_record(
            bad2,
            ident.public_key,
            now=datetime(2026, 12, 23, 0, 0, 10, tzinfo=timezone.utc),
        )


def test_capability_record_rejects_expired() -> None:
    ident = generate_identity(created_at="2026-12-23T00:00:00+00:00")
    signed = sign_capability_record(
        ident.private_key,
        _sample_record(ident.node_id, issued_at="2026-12-23T00:00:00+00:00", ttl_seconds=60),
    )
    # At +61s it is expired.
    with pytest.raises(ValueError, match="expired"):
        verify_capability_record(
            signed,
            ident.public_key,
            now=datetime(2026, 12, 23, 0, 1, 1, tzinfo=timezone.utc),
        )

    # Just before expiry is ok.
    verified = verify_capability_record(
        signed,
        ident.public_key,
        now=datetime(2026, 12, 23, 0, 0, 59, tzinfo=timezone.utc),
    )
    assert verified.node_id == ident.node_id


def test_capability_record_rejects_wrong_key() -> None:
    ident = generate_identity(created_at="2026-12-23T00:00:00+00:00")
    other = generate_identity(created_at="2026-12-23T00:00:00+00:00")
    signed = sign_capability_record(ident.private_key, _sample_record(ident.node_id))
    with pytest.raises(ValueError, match="signature"):
        verify_capability_record(
            signed,
            other.public_key,
            now=datetime(2026, 12, 23, 0, 0, 10, tzinfo=timezone.utc),
        )


def test_role_derivation() -> None:
    node = "A" * 52

    archivist = _sample_record(node, services=("library",), free_storage=100, radios=())
    assert derive_roles(archivist) == ["archivist"]

    oracle = _sample_record(node, services=("inference",), free_storage=0, radios=())
    assert derive_roles(oracle) == ["oracle"]

    gateway = _sample_record(node, services=("source-sync",), free_storage=0, radios=())
    assert derive_roles(gateway) == ["gateway"]

    bridge = _sample_record(node, services=("web-ui",), free_storage=0, radios=("meshtastic",))
    assert derive_roles(bridge) == ["bridge"]

    combo = _sample_record(
        node,
        services=("library", "inference", "source-sync", "web-ui"),
        free_storage=2048,
        radios=("lora",),
    )
    assert derive_roles(combo) == ["archivist", "oracle", "gateway", "bridge"]

    # No library storage => not an archivist (even if library service advertised).
    no_storage = _sample_record(node, services=("library",), free_storage=0, radios=())
    assert derive_roles(no_storage) == []


def test_capability_rejects_unknown_service() -> None:
    node = "A" * 52
    with pytest.raises(ValueError, match="unknown services"):
        _sample_record(node, services=("library", "telepathy"))  # type: ignore[arg-type]
