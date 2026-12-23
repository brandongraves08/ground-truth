"""Radio tools.

Radio control is safety-gated: no autonomous transmission. The send tool is
declared dangerous and requires explicit confirmation at the registry layer.
When no radio hardware/transmitter is provided, operations report unavailable
and sends raise RadioUnavailable.
"""

from __future__ import annotations

from typing import Any, Protocol


class RadioUnavailable(RuntimeError):
    """Raised when radio hardware/transmitter is unavailable."""


class RadioTransmitter(Protocol):
    """Minimal transmitter interface used by send_radio_message."""

    def send(self, text: str) -> Any: ...


def radio_status(*, transmitter: RadioTransmitter | None = None) -> dict[str, Any]:
    """Return radio status.

    Read-only. With no hardware present, returns an unavailable status (not an
    error) so callers can render a clear, recoverable state.
    """
    if transmitter is None:
        return {
            "radio": "unavailable",
            "detail": "no radio hardware detected",
        }
    status = getattr(transmitter, "status", None)
    detail: Any = None
    if callable(status):
        try:
            detail = status()
        except Exception as e:  # pragma: no cover - defensive
            detail = {"error": f"{type(e).__name__}: {e}"}
    return {
        "radio": "available",
        "detail": detail,
    }


def send_radio_message(
    transmitter: RadioTransmitter | None = None,
    text: str = "",
) -> dict[str, Any]:
    """Send a radio message via an injected transmitter.

    IMPORTANT: this function performs the send when called. The registry must
    mark this tool as dangerous/requires_confirmation so dispatch refuses without
    explicit confirmation. Callers must not bypass dispatch.

    Raises RadioUnavailable when no transmitter is present.
    """
    if transmitter is None:
        raise RadioUnavailable("no radio transmitter available")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text must be a non-empty string")
    result = transmitter.send(text)
    return {
        "radio": "sent",
        "text": text,
        "result": result,
    }


__all__ = ["RadioUnavailable", "RadioTransmitter", "radio_status", "send_radio_message"]


def register_radio_tools(
    registry,
    *,
    transmitter: RadioTransmitter | None = None,
) -> None:
    """Register radio tools.

    `radio_status` is read-only. `send_radio_message` is dangerous and requires
    confirmation at dispatch time; the handler only runs after confirmation.
    """
    from .registry import Tool

    registry.register(
        Tool(
            name="radio_status",
            description="Report local radio hardware availability/status.",
            parameters={"type": "object", "properties": {}},
            handler=lambda: radio_status(transmitter=transmitter),
            scope="read",
            requires_confirmation=False,
        )
    )
    registry.register(
        Tool(
            name="send_radio_message",
            description=(
                "Send a radio message. DANGEROUS: requires explicit operator "
                "confirmation and never transmits autonomously."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Message text to send"},
                },
                "required": ["text"],
            },
            handler=lambda text: send_radio_message(transmitter=transmitter, text=text),
            scope="dangerous",
            requires_confirmation=True,
        )
    )
