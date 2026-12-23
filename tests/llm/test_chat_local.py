from __future__ import annotations

import json
import socket
import sqlite3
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

from ground_truth.db import connect, init_schema
from ground_truth.library import ingest_file
from ground_truth.llm import LocalModelClient, ModelUnavailable, answer
from ground_truth.rag.embed import DeterministicTestEmbedder
from ground_truth.rag.index import build_index


def _db(tmp_path: Path) -> sqlite3.Connection:
    conn = connect(tmp_path / "library.db")
    init_schema(conn)
    return conn


def _seed_doc(conn: sqlite3.Connection, tmp_path: Path, name: str, text: str, title: str | None = None) -> int:
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return ingest_file(conn, p, title=title or name)


class _StubState:
    def __init__(self, completion_content: str = "ok", *, status: int = 200) -> None:
        self.completion_content = completion_content
        self.status = status
        self.requests: list[dict[str, Any]] = []
        self.lock = threading.Lock()

    def record(self, item: dict[str, Any]) -> None:
        with self.lock:
            self.requests.append(item)


def _start_stub_server(state: _StubState) -> tuple[ThreadingHTTPServer, str]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
            return

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length else b""
            return json.loads(raw.decode("utf-8")) if raw else {}

        def do_GET(self) -> None:  # noqa: N802
            state.record({"method": "GET", "path": self.path, "headers": dict(self.headers)})
            body = json.dumps({"object": "list", "data": [{"id": "stub-model"}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:  # noqa: N802
            payload = self._read_json()
            state.record(
                {
                    "method": "POST",
                    "path": self.path,
                    "headers": dict(self.headers),
                    "json": payload,
                }
            )
            if state.status != 200:
                body = json.dumps({"error": "boom"}).encode("utf-8")
                self.send_response(state.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            resp = {
                "id": "chatcmpl-stub",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": state.completion_content},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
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
    base_url = f"http://{host}:{port}/v1"
    return server, base_url


@pytest.fixture()
def stub_server():
    servers: list[ThreadingHTTPServer] = []

    def _make(completion_content: str = "ok", *, status: int = 200) -> tuple[_StubState, str]:
        state = _StubState(completion_content=completion_content, status=status)
        server, base_url = _start_stub_server(state)
        servers.append(server)
        return state, base_url

    try:
        yield _make
    finally:
        for s in servers:
            s.shutdown()
            s.server_close()


def _assert_only_stub_hit(monkeypatch: pytest.MonkeyPatch, allowed_port: int) -> list[tuple[str, int]]:
    """Monkeypatch socket connections to ensure only the stub localhost port is used."""
    real_create_connection = socket.create_connection
    seen: list[tuple[str, int]] = []

    def guarded(address, timeout=None, source_address=None):
        host, port = address
        seen.append((host, int(port)))
        # Resolve host for safety; allow only loopback to the stub port.
        if host not in {"127.0.0.1", "localhost", "::1"}:
            raise AssertionError(f"non-local connection attempted: {address}")
        if int(port) != int(allowed_port):
            raise AssertionError(f"unexpected port connection attempted: {address}")
        return real_create_connection(address, timeout=timeout, source_address=source_address)

    monkeypatch.setattr(socket, "create_connection", guarded)
    return seen


def test_cited_answer_maps_n_to_right_citation(tmp_path: Path, stub_server, monkeypatch: pytest.MonkeyPatch) -> None:
    conn = _db(tmp_path)
    _seed_doc(conn, tmp_path, "water.txt", "Boil water for one minute to make it safer to drink.", title="Water Guide")
    _seed_doc(conn, tmp_path, "food.txt", "Store canned beans and rice in a cool dry place.", title="Food Guide")
    _seed_doc(conn, tmp_path, "radio.txt", "A hand crank radio can receive weather alerts.", title="Radio Guide")

    emb = DeterministicTestEmbedder(dim=16)
    build = build_index(conn, emb)
    assert build.status == "ok"

    state, base_url = stub_server("Boil water for at least one minute [1].")
    port = int(base_url.rsplit(":", 1)[1].split("/")[0])
    seen = _assert_only_stub_hit(monkeypatch, port)

    client = LocalModelClient(base_url=base_url, model="stub-model", timeout=5)
    # Use a query that keyword-matches the water doc (FTS5 AND semantics; "water boil" tokens appear).
    result = answer(conn, "water boil", client=client, embedder=emb, k=3)

    assert result.status == "answered"
    assert result.mode == "hybrid"
    assert "Boil water" in result.text
    assert len(result.citations) == 1
    assert result.citations[0].title == "Water Guide"
    assert result.citations[0].chunk_id > 0
    assert result.citations[0].document_id > 0
    assert result.citations[0].path.endswith("water.txt")

    # Stub was the only server hit.
    assert seen
    assert all(host in {"127.0.0.1", "localhost", "::1"} for host, _ in seen)
    assert {p for _, p in seen} == {port}
    assert len(state.requests) == 1
    req = state.requests[0]
    assert req["method"] == "POST"
    assert req["path"] == "/v1/chat/completions"
    payload = req["json"]
    assert payload["model"] == "stub-model"
    # The retrieved water source should be [1] and present in prompt.
    user_msg = payload["messages"][1]["content"]
    assert "[1] Water Guide" in user_msg
    assert "Boil water" in user_msg
    conn.close()


def test_not_covered_path(tmp_path: Path, stub_server, monkeypatch: pytest.MonkeyPatch) -> None:
    conn = _db(tmp_path)
    _seed_doc(conn, tmp_path, "water.txt", "Boil water for one minute to make it safer to drink.", title="Water Guide")

    state, base_url = stub_server("NOT COVERED")
    port = int(base_url.rsplit(":", 1)[1].split("/")[0])
    _assert_only_stub_hit(monkeypatch, port)

    client = LocalModelClient(base_url=base_url, model="stub-model", timeout=5)
    # Query must retrieve the seeded source so we exercise the model NOT COVERED path.
    result = answer(conn, "water boil", client=client, embedder=None, k=3)

    assert result.status == "not_covered"
    assert "do not contain enough information" in result.text.lower()
    assert result.citations == []
    assert len(state.requests) == 1
    conn.close()


def test_no_sources_path_skips_model(tmp_path: Path, stub_server, monkeypatch: pytest.MonkeyPatch) -> None:
    conn = _db(tmp_path)
    # No documents ingested.
    state, base_url = stub_server("should not be called")
    port = int(base_url.rsplit(":", 1)[1].split("/")[0])
    seen = _assert_only_stub_hit(monkeypatch, port)

    client = LocalModelClient(base_url=base_url, model="stub-model", timeout=5)
    result = answer(conn, "what about underwater basket weaving", client=client, embedder=None, k=3)

    assert result.status == "no_sources"
    assert result.citations == []
    assert "no relevant sources" in result.text.lower()
    assert state.requests == []
    assert seen == []  # no network calls at all
    conn.close()


def test_unavailable_when_no_client(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    _seed_doc(conn, tmp_path, "water.txt", "Boil water for one minute to make it safer to drink.", title="Water Guide")

    # Query must retrieve the seeded source so we exercise the no-client path (not no_sources).
    result = answer(conn, "water boil", client=None, embedder=None, k=3)

    assert result.status == "model_unavailable"
    assert result.citations == []
    assert "no cloud fallback" in result.text.lower()
    assert "local model" in result.text.lower()
    conn.close()


def test_unavailable_when_dead_port(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    _seed_doc(conn, tmp_path, "water.txt", "Boil water for one minute to make it safer to drink.", title="Water Guide")

    # Bind a port then close it to get a dead-but-local port.
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    dead_port = s.getsockname()[1]
    s.close()

    client = LocalModelClient(base_url=f"http://127.0.0.1:{dead_port}/v1", model="stub-model", timeout=0.5)
    # Query must retrieve the seeded source so we exercise the dead-port path (not no_sources).
    result = answer(conn, "water boil", client=client, embedder=None, k=3)

    assert result.status == "model_unavailable"
    assert result.citations == []
    assert "no cloud fallback" in result.text.lower()
    conn.close()
