from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.tools.radio_tools import RadioUnavailable, radio_status, send_radio_message
from ground_truth.tools.registry import ConfirmationRequired, Registry, Tool


def test_radio_status_unavailable_without_hardware() -> None:
    status = radio_status()
    assert status["radio"] == "unavailable"
    assert "no radio hardware" in status["detail"].lower()


def test_send_radio_message_raises_when_no_hardware() -> None:
    with pytest.raises(RadioUnavailable, match="no radio transmitter"):
        send_radio_message(transmitter=None, text="hello")


class FakeTransmitter:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.status_calls = 0

    def status(self) -> dict:
        self.status_calls += 1
        return {"connected": True, "node": "fake"}

    def send(self, text: str) -> dict:
        self.sent.append(text)
        return {"ok": True, "n": len(self.sent)}


def test_radio_status_with_injected_transmitter() -> None:
    tx = FakeTransmitter()
    status = radio_status(transmitter=tx)
    assert status["radio"] == "available"
    assert status["detail"] == {"connected": True, "node": "fake"}
    assert tx.status_calls == 1


def test_send_radio_message_requires_confirmation_and_transmits_only_when_confirmed() -> None:
    tx = FakeTransmitter()
    reg = Registry()
    reg.register(
        Tool(
            name="send_radio_message",
            description="Send a message over the radio (operator confirmation required).",
            parameters={
                "type": "object",
                "properties": {"transmitter": {}, "text": {"type": "string"}},
                "required": ["text"],
            },
            handler=send_radio_message,
            scope="dangerous",
            requires_confirmation=True,
        )
    )
    audit: list[dict] = []

    # Unconfirmed: must raise ConfirmationRequired and MUST NOT transmit.
    with pytest.raises(ConfirmationRequired):
        reg.dispatch(
            "send_radio_message",
            {"transmitter": tx, "text": "CQ CQ"},
            confirmed=False,
            audit=audit.append,
        )
    assert tx.sent == []

    # Confirmed: transmits exactly once.
    result = reg.dispatch(
        "send_radio_message",
        {"transmitter": tx, "text": "CQ CQ"},
        confirmed=True,
        audit=audit.append,
    )
    assert tx.sent == ["CQ CQ"]
    assert result["radio"] == "sent"
    assert result["text"] == "CQ CQ"
    assert result["result"] == {"ok": True, "n": 1}

    assert [e["outcome"] for e in audit] == ["confirmation_required", "ok"]
    assert [e["confirmed"] for e in audit] == [False, True]


def test_send_radio_message_with_transmitter_but_unconfirmed_via_registry_no_send() -> None:
    # Redundant but explicit: the dangerous gate is the protection, not the handler.
    tx = FakeTransmitter()
    reg = Registry()
    reg.register(
        Tool(
            name="send_radio_message",
            description="Send radio.",
            parameters={"type": "object", "properties": {"text": {"type": "string"}}},
            handler=lambda text, transmitter=None: send_radio_message(transmitter=transmitter, text=text),
            scope="dangerous",
            requires_confirmation=True,
        )
    )

    with pytest.raises(ConfirmationRequired):
        reg.dispatch("send_radio_message", {"text": "hi", "transmitter": tx}, confirmed=False)
    assert tx.sent == []


def test_send_radio_message_no_hardware_raises_even_if_confirmed() -> None:
    # No hardware => RadioUnavailable (not a silent success). Confirmation gate is
    # separate; when dispatched confirmed, handler runs and surfaces unavailability.
    reg = Registry()
    reg.register(
        Tool(
            name="send_radio_message",
            description="Send radio.",
            parameters={"type": "object", "properties": {"text": {"type": "string"}}},
            handler=send_radio_message,
            scope="dangerous",
            requires_confirmation=True,
        )
    )
    audit: list[dict] = []
    with pytest.raises(RadioUnavailable):
        reg.dispatch(
            "send_radio_message",
            {"text": "hello", "transmitter": None},
            confirmed=True,
            audit=audit.append,
        )
    # handler was invoked (confirmed) but failed with RadioUnavailable
    assert audit[-1]["outcome"] == "error"
    assert audit[-1]["confirmed"] is True
