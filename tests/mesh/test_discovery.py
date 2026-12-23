from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.mesh.discovery import (  # noqa: E402
    SERVICE_TYPE,
    build_mdns_service_record,
    decode_txt_records,
    encode_txt_records,
    parse_mdns_service_record,
)


def test_mdns_record_round_trip() -> None:
    node_id = "JBSWY3DPEHPK3PXP"  # arbitrary base32-like token for shape test
    rec = build_mdns_service_record(node_id=node_id, port=8787, protocol_version="0")
    assert rec["service_type"] == SERVICE_TYPE
    assert rec["port"] == 8787
    assert rec["node_id"] == node_id
    assert rec["txt"]["id"] == node_id
    assert rec["txt"]["port"] == "8787"
    assert rec["txt"]["v"] == "0"
    assert rec["service_name"].endswith(SERVICE_TYPE)

    parsed = parse_mdns_service_record(rec)
    assert parsed == rec


def test_mdns_record_txt_list_round_trip() -> None:
    rec = build_mdns_service_record(node_id="NODE123", port=9999, protocol_version="1")
    txt_list = encode_txt_records(rec["txt"])
    # Order-stable encoding.
    assert txt_list == sorted(txt_list)
    decoded = decode_txt_records(txt_list)
    assert decoded == rec["txt"]

    parsed = parse_mdns_service_record(
        {
            "service_type": rec["service_type"],
            "service_name": rec["service_name"],
            "instance_name": rec["instance_name"],
            "txt_list": txt_list,
        }
    )
    assert parsed["node_id"] == "NODE123"
    assert parsed["port"] == 9999
    assert parsed["protocol_version"] == "1"


def test_mdns_record_rejects_malformed() -> None:
    rec = build_mdns_service_record(node_id="NODE123", port=8787, protocol_version="0")

    bad = dict(rec)
    bad["port"] = 9999  # mismatched with txt
    with pytest.raises(ValueError, match="port does not match"):
        parse_mdns_service_record(bad)

    bad2 = dict(rec)
    bad2["node_id"] = "OTHER"
    with pytest.raises(ValueError, match="node_id does not match"):
        parse_mdns_service_record(bad2)

    bad3 = dict(rec)
    bad3["service_name"] = "wrong._groundtruth._tcp.local."
    with pytest.raises(ValueError, match="service_name"):
        parse_mdns_service_record(bad3)

    with pytest.raises(ValueError):
        build_mdns_service_record(node_id="NODE123", port=70000)
    with pytest.raises(ValueError):
        build_mdns_service_record(node_id="", port=8787)

    with pytest.raises(ValueError):
        decode_txt_records(["novalue"])
    with pytest.raises(ValueError):
        decode_txt_records(["a=1", "a=2"])
