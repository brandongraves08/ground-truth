from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.tools.registry import ConfirmationRequired, Registry, Tool


def test_write_tool_refused_without_confirmation_and_handler_not_called() -> None:
    reg = Registry()
    calls: list[dict] = []

    def handler(path: str) -> dict:
        calls.append({"path": path})
        return {"wrote": path}

    reg.register(
        Tool(
            name="write_note",
            description="Write a note.",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            handler=handler,
            scope="write",
            requires_confirmation=True,
        )
    )
    audit_events: list[dict] = []

    with pytest.raises(ConfirmationRequired, match="confirmation required"):
        reg.dispatch("write_note", {"path": "x.txt"}, confirmed=False, audit=audit_events.append)

    assert calls == []  # handler NEVER called
    assert len(audit_events) == 1
    ev = audit_events[0]
    assert ev["tool"] == "write_note"
    assert ev["arguments"] == {"path": "x.txt"}
    assert ev["confirmed"] is False
    assert ev["outcome"] == "confirmation_required"
    assert "confirmation required" in ev["error"]


def test_dangerous_tool_refused_without_confirmation_and_handler_not_called() -> None:
    reg = Registry()
    calls: list[str] = []

    reg.register(
        Tool(
            name="danger",
            description="Dangerous op.",
            parameters={"type": "object", "properties": {"x": {"type": "string"}}},
            handler=lambda x: calls.append(x) or {"x": x},
            scope="dangerous",
            requires_confirmation=True,
        )
    )

    with pytest.raises(ConfirmationRequired):
        reg.dispatch("danger", {"x": "boom"}, confirmed=False)

    assert calls == []


def test_confirmed_true_runs_handler_and_audits() -> None:
    reg = Registry()
    calls: list[dict] = []

    def handler(text: str) -> dict:
        calls.append({"text": text})
        return {"sent": text}

    reg.register(
        Tool(
            name="send_radio_message",
            description="Send radio message.",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
            handler=handler,
            scope="dangerous",
            requires_confirmation=True,
        )
    )
    audit_events: list[dict] = []

    result = reg.dispatch(
        "send_radio_message",
        {"text": "hello"},
        confirmed=True,
        audit=audit_events.append,
    )

    assert result == {"sent": "hello"}
    assert calls == [{"text": "hello"}]
    assert len(audit_events) == 1
    ev = audit_events[0]
    assert ev["outcome"] == "ok"
    assert ev["confirmed"] is True
    assert ev["tool"] == "send_radio_message"
    assert ev["arguments"] == {"text": "hello"}


def test_audit_written_for_refusal_and_success() -> None:
    reg = Registry()
    calls: list[int] = []
    reg.register(
        Tool(
            name="danger2",
            description="Dangerous op.",
            parameters={"type": "object", "properties": {"n": {"type": "integer"}}},
            handler=lambda n: calls.append(n) or n,
            scope="dangerous",
            requires_confirmation=True,
        )
    )
    audit: list[dict] = []

    with pytest.raises(ConfirmationRequired):
        reg.dispatch("danger2", {"n": 1}, confirmed=False, audit=audit.append)
    assert reg.dispatch("danger2", {"n": 2}, confirmed=True, audit=audit.append) == 2

    assert calls == [2]
    assert [e["outcome"] for e in audit] == ["confirmation_required", "ok"]
    assert [e["confirmed"] for e in audit] == [False, True]
    assert [e["arguments"] for e in audit] == [{"n": 1}, {"n": 2}]
