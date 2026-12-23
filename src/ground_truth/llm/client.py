"""Local-only OpenAI-compatible chat client.

This module speaks the /v1/chat/completions API over HTTP. It is intentionally
restricted to loopback hosts so no prompt, completion, or metadata can be sent
to a cloud endpoint.
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence
from urllib.parse import urlsplit, urlunsplit


_ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}


class ModelUnavailable(RuntimeError):
    """Raised when the local model endpoint cannot be reached or used."""


def _normalize_local_base_url(base_url: str) -> str:
    """Validate and normalize a local-only base URL.

    Only loopback hosts are allowed. Any other host raises ValueError.
    """
    raw = (base_url or "").strip()
    if not raw:
        raise ValueError("base_url must be a non-empty local URL")

    parts = urlsplit(raw)
    if parts.scheme not in {"http", "https"}:
        raise ValueError("base_url must use http or https")
    if not parts.hostname:
        raise ValueError("base_url must include a host")
    if parts.username or parts.password:
        raise ValueError("base_url must not include credentials")

    host = parts.hostname.lower()
    # urlsplit strips brackets from IPv6; normalize ::1 explicitly.
    if host not in _ALLOWED_HOSTS:
        raise ValueError(
            f"base_url host must be localhost/127.0.0.1/::1; got {parts.hostname!r}"
        )

    # Reject sneaky non-local forms like localhost.evil.com (hostname parses as
    # that full name so it's already rejected) and keep path but drop query/fragment.
    path = parts.path or ""
    if path.endswith("/"):
        path = path[:-1]
    # Disallow empty-netloc edge cases.
    netloc = parts.hostname
    if parts.port is not None:
        # Preserve IPv6 bracket formatting.
        if ":" in netloc and not netloc.startswith("["):
            netloc = f"[{netloc}]"
        netloc = f"{netloc}:{parts.port}"
    elif ":" in netloc:
        netloc = f"[{netloc}]"

    normalized = urlunsplit((parts.scheme, netloc, path, "", ""))
    return normalized


@dataclass(slots=True)
class ChatResult:
    """Small structured chat response."""

    content: str
    usage: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


class LocalModelClient:
    """Minimal OpenAI-compatible client locked to loopback."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434/v1",
        model: str = "local-model",
        timeout: float = 30.0,
    ) -> None:
        self.base_url = _normalize_local_base_url(base_url)
        if not isinstance(model, str) or not model.strip():
            raise ValueError("model must be a non-empty string")
        self.model = model.strip()
        self.timeout = float(timeout)
        if self.timeout <= 0:
            raise ValueError("timeout must be positive")

    def _url(self, path: str) -> str:
        suffix = path if path.startswith("/") else f"/{path}"
        return f"{self.base_url}{suffix}"

    def health(self) -> bool:
        """Fast, exception-safe liveness probe."""
        req = urllib.request.Request(
            self._url("/models"),
            method="GET",
            headers={"Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=min(self.timeout, 5.0)) as resp:
                status = getattr(resp, "status", 200)
                return 200 <= int(status) < 300
        except Exception:
            return False

    def chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        **params: Any,
    ) -> ChatResult:
        """Call /v1/chat/completions and return the assistant content.

        Raises:
            ModelUnavailable: on connection, timeout, HTTP, or parse failures.
        """
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [dict(m) for m in messages],
        }
        payload.update(params)
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self._url("/chat/completions"),
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw_bytes = resp.read()
        except (urllib.error.URLError, urllib.error.HTTPError, socket.timeout, TimeoutError, OSError) as e:
            raise ModelUnavailable(f"local model unavailable: {e}") from e
        except Exception as e:
            raise ModelUnavailable(f"local model unavailable: {e}") from e

        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except Exception as e:
            raise ModelUnavailable(f"invalid model response: {e}") from e

        try:
            choices = data.get("choices") or []
            message = choices[0].get("message") or {}
            content = message.get("content")
            if content is None:
                # Some APIs use tool calls or non-string content; keep it safe.
                content = ""
        except Exception as e:
            raise ModelUnavailable(f"malformed model response: {e}") from e

        usage = data.get("usage")
        if not isinstance(usage, dict):
            usage = {}
        return ChatResult(content=str(content), usage=usage, raw=data if isinstance(data, dict) else {})


__all__ = ["LocalModelClient", "ModelUnavailable", "ChatResult", "_normalize_local_base_url"]
