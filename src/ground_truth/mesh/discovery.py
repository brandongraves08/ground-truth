"""mDNS/DNS-SD record helpers for Ground Truth mesh discovery.

Pure functions only: build/parse service records. No socket calls, no
mDNS library dependency. The wire-level integration can use these helpers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

SERVICE_TYPE = "_groundtruth._tcp.local."
DEFAULT_PROTOCOL_VERSION = "0"


def _normalize_service_type(service_type: str) -> str:
    if not isinstance(service_type, str) or not service_type.strip():
        raise ValueError("service_type must be a non-empty string")
    st = service_type.strip()
    # Normalize to a trailing-dot FQDN form.
    if not st.endswith("."):
        st = st + "."
    return st.lower()


def _normalize_node_id(node_id: str) -> str:
    if not isinstance(node_id, str) or not node_id.strip():
        raise ValueError("node_id must be a non-empty string")
    return node_id.strip()


def _escape_txt_value(value: str) -> str:
    # DNS-SD TXT values are bytes; we keep a conservative text escaping.
    return value.replace("\\", "\\\\").replace("=", "\\=").replace("\n", "\\n")


def _unescape_txt_value(value: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(value):
        ch = value[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        if i + 1 >= len(value):
            raise ValueError("invalid TXT escape sequence")
        nxt = value[i + 1]
        if nxt == "n":
            out.append("\n")
            i += 2
        elif nxt in ("\\", "="):
            out.append(nxt)
            i += 2
        else:
            # Unknown escape: be strict to avoid ambiguous parsing.
            raise ValueError("invalid TXT escape sequence")
    return "".join(out)


@dataclass(frozen=True)
class MDNSServiceRecord:
    """A minimal mDNS service advertisement for a Ground Truth node."""

    node_id: str
    port: int
    protocol_version: str = DEFAULT_PROTOCOL_VERSION
    service_type: str = SERVICE_TYPE
    instance_name: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.port, int) or isinstance(self.port, bool) or not (1 <= self.port <= 65535):
            raise ValueError("port must be an integer in 1..65535")
        if not isinstance(self.protocol_version, str) or not self.protocol_version.strip():
            raise ValueError("protocol_version must be a non-empty string")
        # Validate/normalize fields by constructing derived values.
        _normalize_node_id(self.node_id)
        st = _normalize_service_type(self.service_type)
        if st != _normalize_service_type(SERVICE_TYPE):
            raise ValueError(f"unsupported service_type: {self.service_type!r}")

    @property
    def service_name(self) -> str:
        name = self.instance_name or f"ground-truth-{self.node_id[:12].lower()}"
        if not isinstance(name, str) or not name.strip():
            raise ValueError("instance_name must be a non-empty string")
        # Instance name is a single DNS label in our simple model.
        if "." in name:
            raise ValueError("instance_name must not contain '.'")
        return f"{name}.{_normalize_service_type(self.service_type)}"

    def txt_records(self) -> dict[str, str]:
        return {
            "id": self.node_id,
            "port": str(self.port),
            "v": self.protocol_version,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "instance_name": self.instance_name,
            "node_id": self.node_id,
            "port": self.port,
            "protocol_version": self.protocol_version,
            "service_name": self.service_name,
            "service_type": _normalize_service_type(self.service_type),
            "txt": self.txt_records(),
        }


def build_mdns_service_record(
    *,
    node_id: str,
    port: int,
    protocol_version: str = DEFAULT_PROTOCOL_VERSION,
    instance_name: str | None = None,
    service_type: str = SERVICE_TYPE,
) -> dict[str, Any]:
    """Build a JSON-serializable mDNS service record.

    The returned dict is the canonical in-memory representation for tests and
    for higher-level mDNS adapters.
    """
    record = MDNSServiceRecord(
        node_id=_normalize_node_id(node_id),
        port=port,
        protocol_version=protocol_version.strip(),
        service_type=service_type,
        instance_name=instance_name,
    )
    return record.to_dict()


def encode_txt_records(txt: Mapping[str, str]) -> list[str]:
    """Encode TXT record dict into ['k=v', ...] strings (sorted for stability)."""
    if not isinstance(txt, Mapping):
        raise ValueError("txt must be a mapping")
    items: list[str] = []
    for k, v in txt.items():
        if not isinstance(k, str) or not k.strip():
            raise ValueError("TXT key must be a non-empty string")
        if "=" in k or "\n" in k or "\\" in k:
            raise ValueError("TXT key contains invalid characters")
        if not isinstance(v, str):
            raise ValueError("TXT value must be a string")
        items.append(f"{k}={_escape_txt_value(v)}")
    return sorted(items)


def decode_txt_records(items: list[str] | tuple[str, ...]) -> dict[str, str]:
    """Decode ['k=v', ...] TXT record strings into a dict."""
    if not isinstance(items, (list, tuple)):
        raise ValueError("TXT records must be a list of strings")
    out: dict[str, str] = {}
    for item in items:
        if not isinstance(item, str) or not item:
            raise ValueError("TXT record entry must be a non-empty string")
        if "=" not in item:
            raise ValueError(f"invalid TXT record entry: {item!r}")
        key, value = item.split("=", 1)
        if not key:
            raise ValueError("TXT record key must not be empty")
        if key in out:
            raise ValueError(f"duplicate TXT record key: {key}")
        out[key] = _unescape_txt_value(value)
    return out


def parse_mdns_service_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """Parse/validate a service record produced by `build_mdns_service_record`.

    Accepts either the dict form (with `txt` dict) or a dict containing
    `txt_list` (['k=v'] form). Returns a normalized dict.
    """
    if not isinstance(record, Mapping):
        raise ValueError("service record must be a mapping")

    # Accept TXT either as dict or encoded list.
    txt: Mapping[str, Any] | None = record.get("txt") if isinstance(record.get("txt"), Mapping) else None
    if txt is None and "txt_list" in record:
        txt = decode_txt_records(record["txt_list"])  # type: ignore[arg-type]
    if txt is None:
        raise ValueError("service record missing txt")

    try:
        node_id = _normalize_node_id(str(txt["id"]))
        port = int(txt["port"])
        protocol_version = str(txt["v"])
    except KeyError as e:
        raise ValueError(f"service record missing TXT field: {e.args[0]}") from e
    except (TypeError, ValueError) as e:
        raise ValueError(f"service record has invalid TXT fields: {e}") from e

    service_type = _normalize_service_type(str(record.get("service_type", SERVICE_TYPE)))
    service_name = record.get("service_name")
    instance_name = record.get("instance_name")
    if instance_name is not None and (not isinstance(instance_name, str) or not instance_name.strip()):
        raise ValueError("instance_name must be a non-empty string when provided")

    normalized = build_mdns_service_record(
        node_id=node_id,
        port=port,
        protocol_version=protocol_version,
        instance_name=instance_name,
        service_type=service_type,
    )

    # If service_name was provided, ensure it matches the canonical name for the
    # given instance/node.
    if service_name is not None:
        if not isinstance(service_name, str) or not service_name.strip():
            raise ValueError("service_name must be a non-empty string")
        if service_name.strip().lower() != normalized["service_name"].lower():
            raise ValueError("service_name does not match node/instance/service_type")

    # Ensure the record's declared port matches TXT port (when present).
    if "port" in record:
        try:
            declared_port = int(record["port"])
        except Exception as e:
            raise ValueError("service record has invalid port") from e
        if declared_port != port:
            raise ValueError("service record port does not match TXT port")

    if "node_id" in record and str(record["node_id"]).strip() != node_id:
        raise ValueError("service record node_id does not match TXT id")
    if "protocol_version" in record and str(record["protocol_version"]).strip() != protocol_version.strip():
        raise ValueError("service record protocol_version does not match TXT v")

    return normalized


__all__ = [
    "DEFAULT_PROTOCOL_VERSION",
    "MDNSServiceRecord",
    "SERVICE_TYPE",
    "build_mdns_service_record",
    "decode_txt_records",
    "encode_txt_records",
    "parse_mdns_service_record",
]
