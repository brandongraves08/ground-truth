"""Bounded local-model agent loop over the Ground Truth tool layer.

The model is instructed to answer in plain text or emit exactly one JSON tool
call. Tool dispatch goes through Registry.dispatch so confirmation and audit
rules are enforced at the single choke point.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any, Callable

from ground_truth.llm.client import LocalModelClient, ModelUnavailable
from ground_truth.tools.registry import ConfirmationRequired, Registry, UnknownTool


@dataclass(slots=True)
class AgentResult:
    """Structured outcome of an agent run."""

    final_text: str
    status: str  # answered|confirmation_required|max_turns|model_unavailable
    transcript: list[dict[str, Any]] = field(default_factory=list)
    pending: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "final_text": self.final_text,
            "status": self.status,
            "transcript": list(self.transcript),
            "pending": self.pending,
        }


def _json_schema_for_tools(registry: Registry) -> list[dict[str, Any]]:
    catalog: list[dict[str, Any]] = []
    for tool in registry.list_tools():
        catalog.append(
            {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
                "scope": tool.scope,
                "requires_confirmation": tool.requires_confirmation,
            }
        )
    return catalog


def _build_system_prompt(registry: Registry) -> str:
    catalog = _json_schema_for_tools(registry)
    tools_json = json.dumps(catalog, ensure_ascii=False, indent=2)
    return (
        "You are Ground Truth, a local offline assistant. "
        "Use only the provided local tools and the conversation context. "
        "Do not invent sources or claim actions you did not take.\n\n"
        "You may respond in one of two ways:\n"
        "1. Plain final text for the user.\n"
        "2. EXACTLY ONE JSON object to call a tool, with this shape:\n"
        '{"tool": "<tool_name>", "arguments": { ... }}\n\n'
        "Rules for tool calls:\n"
        "- Emit only the JSON object, no surrounding prose.\n"
        "- Call at most one tool per response.\n"
        "- Use only tools from the catalog.\n"
        "- Provide arguments matching the tool parameters.\n"
        "- After you receive a tool result, answer the user in plain text.\n"
        "- If a tool result is an error, you may try a different valid call once; "
        "otherwise explain the problem plainly.\n\n"
        f"Available tools (JSON):\n{tools_json}"
    )


_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def _extract_json_object(text: str) -> dict[str, Any] | None:
    """Tolerantly extract a tool-call JSON object from model output."""
    if not text or not text.strip():
        return None
    candidates: list[str] = []

    # Prefer fenced blocks, but also consider the whole text.
    for m in _FENCE_RE.finditer(text):
        block = m.group(1).strip()
        if block:
            candidates.append(block)
    stripped = text.strip()
    candidates.append(stripped)

    # Also try to locate a balanced-looking {...} region.
    brace_start = stripped.find("{")
    brace_end = stripped.rfind("}")
    if brace_start != -1 and brace_end > brace_start:
        candidates.append(stripped[brace_start : brace_end + 1])

    seen: set[str] = set()
    for cand in candidates:
        if cand in seen:
            continue
        seen.add(cand)
        try:
            obj = json.loads(cand)
        except Exception:
            continue
        if isinstance(obj, dict) and "tool" in obj:
            # Accept {"tool":..., "arguments":...} (arguments optional).
            return obj
    return None


def _coerce_tool_call(obj: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    name = obj.get("tool")
    if not isinstance(name, str) or not name.strip():
        return None
    args = obj.get("arguments", {})
    if args is None:
        args = {}
    if not isinstance(args, dict):
        # Tolerate a JSON-string arguments payload.
        if isinstance(args, str):
            try:
                parsed = json.loads(args)
            except Exception:
                return None
            if not isinstance(parsed, dict):
                return None
            args = parsed
        else:
            return None
    return name.strip(), args


def _format_tool_result(name: str, result: Any) -> str:
    payload = {"tool": name, "ok": True, "result": result}
    return json.dumps(payload, ensure_ascii=False, default=str)


def _format_tool_error(name: str, error: str) -> str:
    payload = {"tool": name, "ok": False, "error": error}
    return json.dumps(payload, ensure_ascii=False)


def _is_bad_arguments_error(exc: Exception) -> bool:
    # Handler/dispatch argument problems surface as TypeError (bad kwargs) or
    # ValueError from tools. LookupError covers missing-id style bad args.
    # Keep this narrow so real bugs still propagate.
    return isinstance(exc, (TypeError, ValueError, LookupError))


def run_agent(
    conn: sqlite3.Connection,
    question: str,
    *,
    client: LocalModelClient,
    registry: Registry,
    max_turns: int = 6,
    confirmed_tools: frozenset[str] = frozenset(),
    audit: Callable[[dict[str, Any]], None] | None = None,
) -> AgentResult:
    """Run a bounded tool-using agent loop.

    Statuses:
    - answered: model produced a final plain-text answer.
    - confirmation_required: a gated tool was requested but not confirmed.
    - max_turns: turn/tool budget exhausted without a final answer.
    - model_unavailable: local model could not be used.
    """
    _ = conn  # reserved by contract; tools are bound by the caller.
    if max_turns <= 0:
        return AgentResult(
            final_text="Agent stopped: max_turns must be positive.",
            status="max_turns",
            transcript=[],
            pending=None,
        )

    messages: list[dict[str, str]] = [
        {"role": "system", "content": _build_system_prompt(registry)},
        {"role": "user", "content": question},
    ]
    transcript: list[dict[str, Any]] = []
    seen_errors: set[str] = set()

    for _turn in range(max_turns):
        try:
            completion = client.chat(messages, temperature=0)
        except ModelUnavailable as e:
            transcript.append(
                {
                    "role": "system",
                    "event": "model_unavailable",
                    "error": str(e),
                }
            )
            return AgentResult(
                final_text=(
                    "The local model is unavailable, so Ground Truth cannot complete this "
                    "request right now. No cloud fallback was used."
                ),
                status="model_unavailable",
                transcript=transcript,
                pending=None,
            )

        content = (completion.content or "").strip()
        transcript.append({"role": "assistant", "content": content})
        messages.append({"role": "assistant", "content": content})

        tool_obj = _extract_json_object(content)
        if tool_obj is None:
            # Plain text answer (or non-tool JSON/text). Treat as final.
            return AgentResult(
                final_text=content,
                status="answered",
                transcript=transcript,
                pending=None,
            )

        parsed = _coerce_tool_call(tool_obj)
        if parsed is None:
            # Malformed tool call: recover as text if there's visible content,
            # otherwise feed a structured error back once.
            # If the object looked like a tool call but arguments were invalid,
            # count it as a bad-arguments error.
            name_hint = tool_obj.get("tool")
            name = name_hint if isinstance(name_hint, str) and name_hint.strip() else "<invalid>"
            err = f"Malformed tool call for {name!s}: expected JSON object with string 'tool' and object 'arguments'."
            error_key = f"bad_call:{name}:{err}"
            if error_key in seen_errors:
                return AgentResult(
                    final_text=err,
                    status="answered",
                    transcript=transcript,
                    pending=None,
                )
            seen_errors.add(error_key)
            tool_msg = _format_tool_error(str(name), err)
            transcript.append({"role": "tool", "name": str(name), "ok": False, "error": err})
            messages.append({"role": "user", "content": f"Tool result:\n{tool_msg}"})
            continue

        name, args = parsed
        pending = {"tool": name, "arguments": args}

        # Confirmation gate mirrors the radio rule: never execute without explicit
        # confirmation when the tool requires it.
        try:
            tool = registry.get(name)
        except UnknownTool as e:
            # Route through dispatch so audit records the unknown-tool attempt.
            try:
                registry.dispatch(name, args, confirmed=(name in confirmed_tools), audit=audit)
            except UnknownTool:
                pass
            err = str(e)
            error_key = f"unknown_tool:{name}:{err}"
            if error_key in seen_errors:
                return AgentResult(
                    final_text=f"Tool call failed: {err}",
                    status="answered",
                    transcript=transcript,
                    pending=None,
                )
            seen_errors.add(error_key)
            tool_msg = _format_tool_error(name, err)
            transcript.append({"role": "tool", "name": name, "ok": False, "error": err})
            messages.append({"role": "user", "content": f"Tool result:\n{tool_msg}"})
            continue

        if tool.requires_confirmation and name not in confirmed_tools:
            transcript.append(
                {
                    "role": "system",
                    "event": "confirmation_required",
                    "tool": name,
                    "arguments": args,
                }
            )
            return AgentResult(
                final_text=(
                    f"Confirmation required before running tool {name!r}. "
                    "No action was taken."
                ),
                status="confirmation_required",
                transcript=transcript,
                pending=pending,
            )

        try:
            result = registry.dispatch(
                name,
                args,
                confirmed=(name in confirmed_tools),
                audit=audit,
            )
        except ConfirmationRequired as e:
            # Defensive: should be caught by the pre-check above, but never execute.
            transcript.append(
                {
                    "role": "system",
                    "event": "confirmation_required",
                    "tool": name,
                    "arguments": args,
                    "error": str(e),
                }
            )
            return AgentResult(
                final_text=str(e),
                status="confirmation_required",
                transcript=transcript,
                pending=pending,
            )
        except UnknownTool as e:
            err = str(e)
            error_key = f"unknown_tool:{name}:{err}"
            if error_key in seen_errors:
                return AgentResult(
                    final_text=f"Tool call failed: {err}",
                    status="answered",
                    transcript=transcript,
                    pending=None,
                )
            seen_errors.add(error_key)
            tool_msg = _format_tool_error(name, err)
            transcript.append({"role": "tool", "name": name, "ok": False, "error": err})
            messages.append({"role": "user", "content": f"Tool result:\n{tool_msg}"})
            continue
        except Exception as e:
            if _is_bad_arguments_error(e):
                err = f"{type(e).__name__}: {e}"
                error_key = f"bad_args:{name}:{err}"
                if error_key in seen_errors:
                    return AgentResult(
                        final_text=f"Tool call failed for {name!r}: {err}",
                        status="answered",
                        transcript=transcript,
                        pending=None,
                    )
                seen_errors.add(error_key)
                tool_msg = _format_tool_error(name, err)
                transcript.append({"role": "tool", "name": name, "ok": False, "error": err})
                messages.append({"role": "user", "content": f"Tool result:\n{tool_msg}"})
                continue
            raise

        tool_msg = _format_tool_result(name, result)
        transcript.append({"role": "tool", "name": name, "ok": True, "result": result})
        messages.append({"role": "user", "content": f"Tool result:\n{tool_msg}"})

    return AgentResult(
        final_text="Agent stopped after reaching the maximum number of turns.",
        status="max_turns",
        transcript=transcript,
        pending=None,
    )


__all__ = ["AgentResult", "run_agent"]
