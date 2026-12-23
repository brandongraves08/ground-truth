"""Signed capability records and role derivation.

Capability records are signed, versioned advertisements of what a node can do.
Roles are derived from capabilities (not assigned/stored).
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from .identity import _b64d, _b64e, public_key_from_raw, public_key_raw


# Fixed service vocabulary (roles derive from these, but the record carries
# the actual services a node advertises).
SERVICE_VOCABULARY: frozenset[str] = frozenset(
    {
        "web-ui",
        "library",
        "inference",
        "kg-query",
        "source-sync",
        "board-dashboard",
    }
)

# Derived roles.
ROLE_ARCHIVIST = "archivist"  # storage + library
ROLE_ORACLE = "oracle"  # inference
ROLE_GATEWAY = "gateway"  # internet link (source sync)
ROLE_BRIDGE = "bridge"  # radio attached

POWER_STATES = {"mains", "battery", "unknown"}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _canonical_json(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(
        dict(payload),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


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
        # Treat naive timestamps as UTC for deterministic offline behavior.
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_str_list(values: Any, *, field_name: str) -> list[str]:
    if not isinstance(values, (list, tuple)):
        raise ValueError(f"{field_name} must be a list of strings")
    out: list[str] = []
    for v in values:
        if not isinstance(v, str) or not v.strip():
            raise ValueError(f"{field_name} entries must be non-empty strings")
        out.append(v.strip())
    return out


@dataclass(frozen=True)
class ModelAdvertisement:
    """A model a node can serve."""

    name: str
    size_class: str
    runtime: str

    def __post_init__(self) -> None:
        for attr in ("name", "size_class", "runtime"):
            val = getattr(self, attr)
            if not isinstance(val, str) or not val.strip():
                raise ValueError(f"model {attr} must be a non-empty string")

    def to_dict(self) -> dict[str, str]:
        return {
            "name": self.name,
            "runtime": self.runtime,
            "size_class": self.size_class,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ModelAdvertisement":
        try:
            return cls(
                name=str(data["name"]),
                size_class=str(data["size_class"]),
                runtime=str(data["runtime"]),
            )
        except KeyError as e:
            raise ValueError(f"model advertisement missing field: {e.args[0]}") from e


@dataclass(frozen=True)
class CapabilityRecord:
    """A signed, expiring capability advertisement."""

    node_id: str
    protocol_version: str
    platform: str
    arch: str
    free_storage: int
    models: tuple[ModelAdvertisement, ...] = field(default_factory=tuple)
    services: tuple[str, ...] = field(default_factory=tuple)
    radios: tuple[str, ...] = field(default_factory=tuple)
    power_state: str = "unknown"
    issued_at: str = field(default_factory=_utc_now_iso)
    ttl_seconds: int = 300
    signature: str = ""  # base64 Ed25519 signature

    def __post_init__(self) -> None:
        if not isinstance(self.node_id, str) or not self.node_id.strip():
            raise ValueError("node_id must be a non-empty string")
        if not isinstance(self.protocol_version, str) or not self.protocol_version.strip():
            raise ValueError("protocol_version must be a non-empty string")
        if not isinstance(self.platform, str) or not self.platform.strip():
            raise ValueError("platform must be a non-empty string")
        if not isinstance(self.arch, str) or not self.arch.strip():
            raise ValueError("arch must be a non-empty string")
        if not isinstance(self.free_storage, int) or isinstance(self.free_storage, bool) or self.free_storage < 0:
            raise ValueError("free_storage must be a non-negative integer")
        if not isinstance(self.ttl_seconds, int) or isinstance(self.ttl_seconds, bool) or self.ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be a positive integer")
        if self.power_state not in POWER_STATES:
            raise ValueError(f"power_state must be one of {sorted(POWER_STATES)}")
        # Validate timestamp format eagerly.
        _parse_iso8601(self.issued_at)

        # Normalize/validate models.
        normalized_models: list[ModelAdvertisement] = []
        for m in self.models:
            if isinstance(m, ModelAdvertisement):
                normalized_models.append(m)
            elif isinstance(m, Mapping):
                normalized_models.append(ModelAdvertisement.from_dict(m))
            else:
                raise ValueError("models entries must be ModelAdvertisement or dict")
        object.__setattr__(self, "models", tuple(normalized_models))

        # Normalize/validate services.
        services = tuple(_normalize_str_list(list(self.services), field_name="services"))
        unknown = sorted(set(services) - SERVICE_VOCABULARY)
        if unknown:
            raise ValueError(f"unknown services: {unknown}")
        object.__setattr__(self, "services", services)

        # Normalize/validate radios.
        radios = tuple(_normalize_str_list(list(self.radios), field_name="radios"))
        object.__setattr__(self, "radios", radios)

    def payload(self) -> dict[str, Any]:
        """Canonical payload covered by the signature."""
        return {
            "arch": self.arch,
            "free_storage": self.free_storage,
            "issued_at": self.issued_at,
            "models": [m.to_dict() for m in self.models],
            "node_id": self.node_id,
            "platform": self.platform,
            "power_state": self.power_state,
            "protocol_version": self.protocol_version,
            "radios": list(self.radios),
            "services": list(self.services),
            "ttl_seconds": self.ttl_seconds,
        }

    def to_dict(self) -> dict[str, Any]:
        data = self.payload()
        data["signature"] = self.signature
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "CapabilityRecord":
        try:
            models_raw = data.get("models", [])
            models = tuple(
                ModelAdvertisement.from_dict(m) if isinstance(m, Mapping) else m
                for m in models_raw
            )
            return cls(
                node_id=str(data["node_id"]),
                protocol_version=str(data["protocol_version"]),
                platform=str(data["platform"]),
                arch=str(data["arch"]),
                free_storage=int(data["free_storage"]),
                models=models,
                services=tuple(data.get("services", [])),
                radios=tuple(data.get("radios", [])),
                power_state=str(data.get("power_state", "unknown")),
                issued_at=str(data["issued_at"]),
                ttl_seconds=int(data["ttl_seconds"]),
                signature=str(data.get("signature", "")),
            )
        except KeyError as e:
            raise ValueError(f"capability record missing field: {e.args[0]}") from e
        except (TypeError, ValueError) as e:
            raise ValueError(f"invalid capability record: {e}") from e

    def is_expired(self, *, now: datetime | None = None) -> bool:
        now_dt = now.astimezone(timezone.utc) if now else datetime.now(timezone.utc)
        issued = _parse_iso8601(self.issued_at)
        age = (now_dt - issued).total_seconds()
        # Expired when age exceeds ttl. Negative age (future-issued) is not
        # treated as expired here; signature/validity is separate.
        return age > self.ttl_seconds


def sign_capability_record(
    private_key: Ed25519PrivateKey,
    record: CapabilityRecord | Mapping[str, Any],
) -> CapabilityRecord:
    """Return a copy of `record` signed with `private_key`."""
    rec = record if isinstance(record, CapabilityRecord) else CapabilityRecord.from_dict(record)
    sig = private_key.sign(_canonical_json(rec.payload()))
    return CapabilityRecord(
        node_id=rec.node_id,
        protocol_version=rec.protocol_version,
        platform=rec.platform,
        arch=rec.arch,
        free_storage=rec.free_storage,
        models=rec.models,
        services=rec.services,
        radios=rec.radios,
        power_state=rec.power_state,
        issued_at=rec.issued_at,
        ttl_seconds=rec.ttl_seconds,
        signature=_b64e(sig),
    )


def verify_capability_record(
    record: CapabilityRecord | Mapping[str, Any],
    public_key: Ed25519PublicKey | bytes | str,
    *,
    now: datetime | None = None,
) -> CapabilityRecord:
    """Verify signature and expiry for a capability record.

    `public_key` may be an Ed25519PublicKey, raw bytes, or base64 raw bytes.
    Returns the normalized CapabilityRecord on success. Raises ValueError on
    tampering, bad signature, or expiry.
    """
    rec = record if isinstance(record, CapabilityRecord) else CapabilityRecord.from_dict(record)
    if not rec.signature:
        raise ValueError("capability record is not signed")

    if isinstance(public_key, Ed25519PublicKey):
        pub = public_key
    elif isinstance(public_key, (bytes, bytearray)):
        pub = public_key_from_raw(bytes(public_key))
    elif isinstance(public_key, str):
        pub = public_key_from_raw(_b64d(public_key))
    else:
        raise ValueError("unsupported public key type")

    try:
        signature = _b64d(rec.signature)
    except ValueError as e:
        raise ValueError("capability record has invalid signature encoding") from e

    try:
        pub.verify(signature, _canonical_json(rec.payload()))
    except InvalidSignature as e:
        raise ValueError("capability record signature is invalid") from e

    if rec.is_expired(now=now):
        raise ValueError("capability record is expired")

    return rec


def derive_roles(record: CapabilityRecord | Mapping[str, Any]) -> list[str]:
    """Derive roles from a capability record.

    Roles are derived, not stored:
    - archivist: storage + library (has library service and advertises storage)
    - oracle: inference (has inference service)
    - gateway: internet link (has source-sync service)
    - bridge: radio (has attached radio hardware)
    """
    rec = record if isinstance(record, CapabilityRecord) else CapabilityRecord.from_dict(record)
    services = set(rec.services)
    roles: list[str] = []
    if "library" in services and rec.free_storage > 0:
        roles.append(ROLE_ARCHIVIST)
    if "inference" in services:
        roles.append(ROLE_ORACLE)
    if "source-sync" in services:
        roles.append(ROLE_GATEWAY)
    if len(rec.radios) > 0:
        roles.append(ROLE_BRIDGE)
    return roles


__all__ = [
    "CapabilityRecord",
    "ModelAdvertisement",
    "POWER_STATES",
    "ROLE_ARCHIVIST",
    "ROLE_BRIDGE",
    "ROLE_GATEWAY",
    "ROLE_ORACLE",
    "SERVICE_VOCABULARY",
    "derive_roles",
    "sign_capability_record",
    "verify_capability_record",
]
