"""Tool registry with scope and confirmation gating.

Dispatch is the single choke point: it validates the tool name, enforces
confirmation for gated tools, records an audit event for every attempt, and only
then invokes the handler.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

_ALLOWED_SCOPES = {"read", "write", "dangerous"}


class ToolError(RuntimeError):
    """Base class for tool-layer errors."""


class UnknownTool(ToolError):
    """Raised when a tool name is not registered."""


class ConfirmationRequired(ToolError):
    """Raised when a gated tool is dispatched without confirmation."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _is_json_schema_dict(value: Any) -> bool:
    return isinstance(value, dict)


@dataclass(slots=True)
class Tool:
    """A registered tool definition."""

    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., Any]
    scope: str = "read"
    requires_confirmation: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("tool name must be a non-empty string")
        self.name = self.name.strip()
        if not isinstance(self.description, str) or not self.description.strip():
            raise ValueError("tool description must be a non-empty string")
        if not _is_json_schema_dict(self.parameters):
            raise ValueError("tool parameters must be a JSON-schema dict")
        if not callable(self.handler):
            raise ValueError("tool handler must be callable")
        if self.scope not in _ALLOWED_SCOPES:
            raise ValueError(f"tool scope must be one of {sorted(_ALLOWED_SCOPES)}")
        if not isinstance(self.requires_confirmation, bool):
            raise ValueError("requires_confirmation must be a bool")


@dataclass
class Registry:
    """In-memory tool registry and dispatcher."""

    _tools: dict[str, Tool] = field(default_factory=dict)

    def register(self, tool: Tool) -> None:
        """Register a tool, rejecting duplicate names."""
        if tool.name in self._tools:
            raise ValueError(f"duplicate tool name: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError as e:
            raise UnknownTool(f"unknown tool: {name}") from e

    def list_tools(self) -> list[Tool]:
        return [self._tools[name] for name in sorted(self._tools)]

    def dispatch(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        confirmed: bool = False,
        audit: Callable[[dict[str, Any]], None] | None = None,
    ) -> Any:
        """Dispatch a tool call.

        Confirmation is enforced before handler execution. An audit record is
        emitted for every attempt (including refusals and unknown-tool errors).
        The audit record never includes return values or file contents.
        """
        args = dict(arguments or {})
        at = _utc_now_iso()
        record: dict[str, Any] = {
            "tool": name,
            "arguments": args,
            "confirmed": bool(confirmed),
            "outcome": "unknown",
            "at": at,
        }

        def _emit(outcome: str, *, error: str | None = None) -> None:
            record["outcome"] = outcome
            if error is not None:
                record["error"] = error
            else:
                record.pop("error", None)
            if audit is not None:
                audit(dict(record))

        try:
            tool = self.get(name)
        except UnknownTool as e:
            _emit("unknown_tool", error=str(e))
            raise

        if tool.requires_confirmation and not confirmed:
            err = ConfirmationRequired(
                f"confirmation required for {tool.scope} tool: {tool.name}"
            )
            _emit("confirmation_required", error=str(err))
            raise err

        try:
            result = tool.handler(**args)
        except Exception as e:
            # Do not swallow confirmation errors (should not come from handlers,
            # but preserve the type if they do).
            if isinstance(e, ConfirmationRequired):
                _emit("confirmation_required", error=str(e))
                raise
            _emit("error", error=f"{type(e).__name__}: {e}")
            raise

        _emit("ok")
        return result


def default_registry() -> Registry:
    """Return an empty registry. Callers register the tools they expose."""
    return Registry()


__all__ = [
    "Tool",
    "ToolError",
    "UnknownTool",
    "ConfirmationRequired",
    "Registry",
    "default_registry",
]
