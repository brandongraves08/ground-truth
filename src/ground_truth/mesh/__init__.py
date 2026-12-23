"""Ground Truth mesh core: identity, capabilities, pairing, discovery.

Pure logic only (no networking at import/test time). See
docs/planning/2026-12-19-mesh-node-protocol.md for the protocol spec.
"""

from .identity import (
    IdentityRecord,
    NodeIdentity,
    generate_identity,
    node_id_from_public_key,
    sign_identity_record,
    verify_identity_record,
)
from .capabilities import (
    CapabilityRecord,
    ModelAdvertisement,
    derive_roles,
    sign_capability_record,
    verify_capability_record,
)
from .pairing import (
    PairingToken,
    PeerGrantStore,
    Scope,
    compute_spki_fingerprint,
    constant_time_compare,
    decode_qr_payload,
    encode_qr_payload,
    generate_pairing_token,
    verify_peer_fingerprint,
)
from .discovery import (
    SERVICE_TYPE,
    build_mdns_service_record,
    parse_mdns_service_record,
)

__all__ = [
    "CapabilityRecord",
    "IdentityRecord",
    "ModelAdvertisement",
    "NodeIdentity",
    "PairingToken",
    "PeerGrantStore",
    "SERVICE_TYPE",
    "Scope",
    "build_mdns_service_record",
    "compute_spki_fingerprint",
    "constant_time_compare",
    "decode_qr_payload",
    "derive_roles",
    "encode_qr_payload",
    "generate_identity",
    "generate_pairing_token",
    "node_id_from_public_key",
    "parse_mdns_service_record",
    "sign_capability_record",
    "sign_identity_record",
    "verify_capability_record",
    "verify_identity_record",
    "verify_peer_fingerprint",
]
