from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

import pytest

# Make src importable when running `python -m pytest tests/agent -q`
ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.agent import run_agent
from ground_truth.llm.client import ChatResult, ModelUnavailable
from ground_truth.tools.registry import Registry, Tool


class ScriptedClient:
    """Fake local model client that returns scripted completions and records calls."""

    def __init__(self, responses: Sequence[str | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def chat(self, messages: Sequence[Mapping[str, Any]], **params: Any) -> ChatResult:
        self.calls.append(
            {
                "messages": [dict(m) for m in messages],
                "params": dict(params),
            }
        )
        if not self._responses:
            raise AssertionError("ScriptedClient exhausted; no more responses")
        next_item = self._responses.pop(0)
        if isinstance(next_item, Exception):
            raise next_item
        return ChatResult(content=next_item, usage={}, raw={})


def _registry_with_search_and_send(*, send_calls: list[dict[str, Any]]) -> Registry:
    reg = Registry()
    reg.register(
        Tool(
            name="search_library",
            description="Search the local library.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "limit": {"type": "integer"},
                },
                "required": ["query"],
            },
            handler=lambda query, limit=5: {
                "hits": [
                    {
                        "document_id": 1,
                        "title": "Water Guide",
                        "page": 2,
                        "chunk_id": 7,
                        "snippet": f"Store water safely. ({query})",
                    }
                ][:limit]
            },
            scope="read",
            requires_confirmation=False,
        )
    )
    reg.register(
        Tool(
            name="send_radio_message",
            description="Send a radio message (requires confirmation).",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
            handler=lambda text: send_calls.append({"text": text}) or {"sent": text},
            scope="dangerous",
            requires_confirmation=True,
        )
    )
    return reg


def test_tool_round_trip_search_then_answer() -> None:
    send_calls: list[dict[str, Any]] = []
    reg = _registry_with_search_and_send(send_calls=send_calls)
    client = ScriptedClient(
        [
            '{"tool":"search_library","arguments":{"query":"water storage","limit":3}}',
            "Based on Water Guide [1] page 2, store water safely.",
        ]
    )
    audit: list[dict[str, Any]] = []

    result = run_agent(
        conn=None,  # type: ignore[arg-type]
        question="How should I store water?",
        client=client,
        registry=reg,
        max_turns=4,
        audit=audit.append,
    )

    assert result.status == "answered"
    assert "Water Guide" in result.final_text
    assert result.pending is None
    assert send_calls == []

    # Model saw the tool result on the second call.
    assert len(client.calls) == 2
    second_messages = client.calls[1]["messages"]
    assert second_messages[0]["role"] == "system"
    assert "search_library" in second_messages[0]["content"]
    # last message is the tool result fed back to the model
    assert second_messages[-1]["role"] == "user"
    assert "Tool result:" in second_messages[-1]["content"]
    assert '"tool": "search_library"' in second_messages[-1]["content"]
    assert "Water Guide" in second_messages[-1]["content"]

    # Transcript contains tool call result.
    tool_entries = [t for t in result.transcript if t.get("role") == "tool"]
    assert len(tool_entries) == 1
    assert tool_entries[0]["name"] == "search_library"
    assert tool_entries[0]["ok"] is True

    # Registry audit captured the dispatch.
    assert len(audit) == 1
    assert audit[0]["tool"] == "search_library"
    assert audit[0]["outcome"] == "ok"


def test_confirmation_gate_stops_loop_and_does_not_execute() -> None:
    send_calls: list[dict[str, Any]] = []
    reg = _registry_with_search_and_send(send_calls=send_calls)
    client = ScriptedClient(
        ['{"tool":"send_radio_message","arguments":{"text":"CQ CQ"}}']
    )
    audit: list[dict[str, Any]] = []

    result = run_agent(
        conn=None,  # type: ignore[arg-type]
        question="Send CQ on the radio",
        client=client,
        registry=reg,
        max_turns=4,
        confirmed_tools=frozenset(),  # not confirmed
        audit=audit.append,
    )

    assert result.status == "confirmation_required"
    assert result.pending == {"tool": "send_radio_message", "arguments": {"text": "CQ CQ"}}
    assert "Confirmation required" in result.final_text
    assert send_calls == []  # handler never called
    assert len(client.calls) == 1  # loop stopped before second model turn
    assert audit == []  # dispatch was never executed (pre-gated)

    # Transcript records the gate.
    assert any(
        t.get("event") == "confirmation_required" and t.get("tool") == "send_radio_message"
        for t in result.transcript
    )


def test_confirmation_allows_execution_when_tool_confirmed() -> None:
    send_calls: list[dict[str, Any]] = []
    reg = _registry_with_search_and_send(send_calls=send_calls)
    client = ScriptedClient(
        [
            '{"tool":"send_radio_message","arguments":{"text":"CQ CQ"}}',
            "Message sent.",
        ]
    )
    audit: list[dict[str, Any]] = []

    result = run_agent(
        conn=None,  # type: ignore[arg-type]
        question="Send CQ on the radio",
        client=client,
        registry=reg,
        max_turns=4,
        confirmed_tools=frozenset({"send_radio_message"}),
        audit=audit.append,
    )

    assert result.status == "answered"
    assert result.final_text == "Message sent."
    assert send_calls == [{"text": "CQ CQ"}]
    assert len(audit) == 1
    assert audit[0]["tool"] == "send_radio_message"
    assert audit[0]["confirmed"] is True
    assert audit[0]["outcome"] == "ok"


def test_unknown_tool_error_fed_back_once_then_gives_up() -> None:
    reg = Registry()  # no tools
    client = ScriptedClient(
        [
            '{"tool":"missing_tool","arguments":{}}',
            '{"tool":"missing_tool","arguments":{}}',  # same error again
            "should not be reached",
        ]
    )

    result = run_agent(
        conn=None,  # type: ignore[arg-type]
        question="do something",
        client=client,
        registry=reg,
        max_turns=5,
    )

    assert result.status == "answered"
    assert "unknown tool" in result.final_text.lower() or "missing_tool" in result.final_text
    # first response -> unknown tool fed back; second response repeats same error -> give up.
    assert len(client.calls) == 2

    tool_errors = [t for t in result.transcript if t.get("role") == "tool" and t.get("ok") is False]
    assert len(tool_errors) == 1
    assert "unknown tool" in tool_errors[0]["error"]


def test_bad_arguments_fed_back_once_then_gives_up() -> None:
    reg = Registry()
    reg.register(
        Tool(
            name="needs_q",
            description="Needs q.",
            parameters={
                "type": "object",
                "properties": {"q": {"type": "string"}},
                "required": ["q"],
            },
            handler=lambda q: {"q": q},
            scope="read",
        )
    )
    client = ScriptedClient(
        [
            '{"tool":"needs_q","arguments":{"wrong": "x"}}',  # TypeError: unexpected kwarg
            '{"tool":"needs_q","arguments":{"wrong": "y"}}',  # same class of error again
        ]
    )

    result = run_agent(
        conn=None,  # type: ignore[arg-type]
        question="search",
        client=client,
        registry=reg,
        max_turns=5,
    )

    assert result.status == "answered"
    assert "needs_q" in result.final_text
    assert "TypeError" in result.final_text or "failed" in result.final_text.lower()
    assert len(client.calls) == 2


def test_bad_json_recovers_to_text() -> None:
    reg = Registry()
    client = ScriptedClient(
        [
            "Here is the answer: not JSON, just text.",
        ]
    )

    result = run_agent(
        conn=None,  # type: ignore[arg-type]
        question="hello",
        client=client,
        registry=reg,
        max_turns=3,
    )

    assert result.status == "answered"
    assert result.final_text == "Here is the answer: not JSON, just text."
    assert result.pending is None
    assert len(client.calls) == 1


def test_json_fence_tool_call_is_parsed() -> None:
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
    client = ScriptedClient(
        [
            "```json\n{\"tool\": \"ping\", \"arguments\": {}}\n```",
            "pong received",
        ]
    )

    result = run_agent(
        conn=None,  # type: ignore[arg-type]
        question="ping",
        client=client,
        registry=reg,
        max_turns=3,
    )

    assert result.status == "answered"
    assert result.final_text == "pong received"
    assert len(client.calls) == 2


def test_model_unavailable_returns_status_no_exception() -> None:
    reg = Registry()
    client = ScriptedClient([ModelUnavailable("connection refused")])

    result = run_agent(
        conn=None,  # type: ignore[arg-type]
        question="hello",
        client=client,
        registry=reg,
        max_turns=3,
    )

    assert result.status == "model_unavailable"
    assert "unavailable" in result.final_text.lower()
    assert "no cloud fallback" in result.final_text.lower()
    assert result.pending is None
    assert any(t.get("event") == "model_unavailable" for t in result.transcript)


def test_max_turns_returns_status() -> None:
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
    # Model keeps calling the tool forever.
    client = ScriptedClient(
        ['{"tool":"ping","arguments":{}}' for _ in range(10)]
    )

    result = run_agent(
        conn=None,  # type: ignore[arg-type]
        question="loop",
        client=client,
        registry=reg,
        max_turns=3,
    )

    assert result.status == "max_turns"
    assert "maximum" in result.final_text.lower()
    assert len(client.calls) == 3
    tool_entries = [t for t in result.transcript if t.get("role") == "tool" and t.get("ok") is True]
    assert len(tool_entries) == 3


def test_malformed_tool_call_recovers_when_not_repeated() -> None:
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
    client = ScriptedClient(
        [
            '{"tool": 123, "arguments": {}}',  # malformed (tool name not string)
            '{"tool":"ping","arguments":{}}',   # recovers
            "done",
        ]
    )

    result = run_agent(
        conn=None,  # type: ignore[arg-type]
        question="ping",
        client=client,
        registry=reg,
        max_turns=5,
    )

    assert result.status == "answered"
    assert result.final_text == "done"
    # malformed -> error fed back, then good tool call, then final
    assert len(client.calls) == 3
