from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.tools.registry import (
    ConfirmationRequired,
    Registry,
    Tool,
    UnknownTool,
)


def test_register_rejects_duplicate_name() -> None:
    reg = Registry()
    reg.register(
        Tool(
            name="echo",
            description="Echo back.",
            parameters={"type": "object", "properties": {"x": {"type": "string"}}},
            handler=lambda x: x,
            scope="read",
        )
    )
    with pytest.raises(ValueError, match="duplicate tool name"):
        reg.register(
            Tool(
                name="echo",
                description="Another echo.",
                parameters={"type": "object", "properties": {}},
                handler=lambda: None,
                scope="read",
            )
        )


def test_unknown_tool_raises_and_audits() -> None:
    reg = Registry()
    audit_events: list[dict] = []

    with pytest.raises(UnknownTool, match="unknown tool"):
        reg.dispatch("nope", {"a": 1}, audit=audit_events.append)

    assert len(audit_events) == 1
    ev = audit_events[0]
    assert ev["tool"] == "nope"
    assert ev["arguments"] == {"a": 1}
    assert ev["confirmed"] is False
    assert ev["outcome"] == "unknown_tool"
    assert isinstance(ev["at"], str) and ev["at"]


def test_read_tool_runs_without_confirmation() -> None:
    reg = Registry()
    calls: list[dict] = []

    def handler(q: str, limit: int = 5) -> dict:
        calls.append({"q": q, "limit": limit})
        return {"ok": True, "q": q, "limit": limit}

    reg.register(
        Tool(
            name="search_library",
            description="Search.",
            parameters={
                "type": "object",
                "properties": {"q": {"type": "string"}, "limit": {"type": "integer"}},
                "required": ["q"],
            },
            handler=handler,
            scope="read",
            requires_confirmation=False,
        )
    )

    result = reg.dispatch("search_library", {"q": "water", "limit": 3})

    assert result == {"ok": True, "q": "water", "limit": 3}
    assert calls == [{"q": "water", "limit": 3}]


def test_dispatch_audit_record_on_success() -> None:
    reg = Registry()
    reg.register(
        Tool(
            name="ping",
            description="Ping.",
            parameters={"type": "object", "properties": {}},
            handler=lambda: "pong",
            scope="read",
        )
    )
    audit_events: list[dict] = []
    result = reg.dispatch("ping", {}, confirmed=False, audit=audit_events.append)

    assert result == "pong"
    assert len(audit_events) == 1
    ev = audit_events[0]
    assert ev["tool"] == "ping"
    assert ev["arguments"] == {}
    assert ev["confirmed"] is False
    assert ev["outcome"] == "ok"
    assert "T" in ev["at"]  # ISO timestamp
    # audit must not contain result/content
    assert "result" not in ev
    assert "pong" not in str(ev)


def test_dispatch_never_swallows_confirmation_required_from_handler() -> None:
    # Even if a handler raises ConfirmationRequired (shouldn't happen), dispatch
    # must not swallow it.
    reg = Registry()

    def bad_handler() -> None:
        raise ConfirmationRequired("handler said no")

    reg.register(
        Tool(
            name="bad",
            description="Bad.",
            parameters={"type": "object", "properties": {}},
            handler=bad_handler,
            scope="read",
            requires_confirmation=False,
        )
    )
    audit_events: list[dict] = []
    with pytest.raises(ConfirmationRequired, match="handler said no"):
        reg.dispatch("bad", {}, audit=audit_events.append)

    assert audit_events[-1]["outcome"] == "confirmation_required"
