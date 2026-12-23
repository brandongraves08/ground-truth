from __future__ import annotations

import json
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

# Make src importable when running `python -m pytest tests/llm -q`
ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.llm.client import LocalModelClient, ModelUnavailable


class _StubState:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.lock = threading.Lock()

    def record(self, item: dict[str, Any]) -> None:
        with self.lock:
            self.requests.append(item)


def _start_stub_server(state: _StubState) -> tuple[ThreadingHTTPServer, str]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
            return

        def do_GET(self) -> None:  # noqa: N802
            state.record({"method": "GET", "path": self.path})
            body = json.dumps({"object": "list", "data": []}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length else b"{}"
            payload = json.loads(raw.decode("utf-8"))
            state.record({"method": "POST", "path": self.path, "json": payload})
            resp = {
                "choices": [{"message": {"role": "assistant", "content": "hello [1]"}}],
                "usage": {"total_tokens": 3},
            }
            body = json.dumps(resp).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    return server, f"http://{host}:{port}/v1"


@pytest.fixture()
def stub_server():
    state = _StubState()
    server, base_url = _start_stub_server(state)
    try:
        yield state, base_url
    finally:
        server.shutdown()
        server.server_close()


def test_non_local_base_url_rejected_at_construction() -> None:
    bad_urls = [
        "https://api.openai.com/v1",
        "http://example.com/v1",
        "http://8.8.8.8/v1",
        "http://localhost.evil.com/v1",
        "http://127.0.0.1.evil.com/v1",
        "http://[::2]/v1",
        "ftp://127.0.0.1/v1",
        "http://user:pass@127.0.0.1/v1",
        "",
        "   ",
    ]
    for url in bad_urls:
        with pytest.raises(ValueError):
            LocalModelClient(base_url=url, model="m")


def test_localhost_variants_allowed(stub_server) -> None:
    _state, base_url = stub_server
    # 127.0.0.1 is what stub uses.
    client = LocalModelClient(base_url=base_url, model="stub-model")
    assert client.base_url.startswith("http://127.0.0.1:")

    client2 = LocalModelClient(base_url="http://localhost:11434/v1", model="m")
    assert client2.base_url == "http://localhost:11434/v1"

    client3 = LocalModelClient(base_url="http://[::1]:11434/v1", model="m")
    assert "[::1]" in client3.base_url


def test_no_request_goes_anywhere_but_stub(stub_server, monkeypatch: pytest.MonkeyPatch) -> None:
    state, base_url = stub_server
    port = int(base_url.rsplit(":", 1)[1].split("/")[0])

    real_create_connection = socket.create_connection
    seen: list[tuple[str, int]] = []

    def guarded(address, timeout=None, source_address=None):
        host, port_ = address
        seen.append((host, int(port_)))
        if host not in {"127.0.0.1", "localhost", "::1"}:
            raise AssertionError(f"non-local connection attempted: {address}")
        if int(port_) != port:
            raise AssertionError(f"unexpected port: {address}")
        return real_create_connection(address, timeout=timeout, source_address=source_address)

    monkeypatch.setattr(socket, "create_connection", guarded)

    client = LocalModelClient(base_url=base_url, model="stub-model", timeout=5)
    assert client.health() is True
    result = client.chat([{"role": "user", "content": "hi"}])

    assert result.content == "hello [1]"
    assert seen
    assert {p for _, p in seen} == {port}
    assert all(h in {"127.0.0.1", "localhost", "::1"} for h, _ in seen)
    # Both the GET /models and POST /chat/completions hit the stub.
    assert [r["path"] for r in state.requests] == ["/v1/models", "/v1/chat/completions"]


def test_chat_raises_model_unavailable_on_http_error(stub_server) -> None:
    # Use a stub that returns 500 by pointing at a closed port on localhost instead.
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    dead_port = s.getsockname()[1]
    s.close()
    client = LocalModelClient(base_url=f"http://127.0.0.1:{dead_port}/v1", model="stub-model", timeout=0.5)
    with pytest.raises(ModelUnavailable):
        client.chat([{"role": "user", "content": "hi"}])


def test_health_is_exception_safe() -> None:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    dead_port = s.getsockname()[1]
    s.close()
    client = LocalModelClient(base_url=f"http://127.0.0.1:{dead_port}/v1", model="stub-model", timeout=0.2)
    assert client.health() is False
