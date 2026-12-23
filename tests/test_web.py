"""Web UI route tests for Ground Truth.

Covers every route with (a) empty DB and (b) populated DB, plus degrade states,
404, search edge cases, chat POST without model, and no outbound network.
"""

from __future__ import annotations

import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.app import create_app
from ground_truth.db import connect, init_schema
from ground_truth.library import ingest_file


def _guard_no_outbound_network(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """Block outbound network. Allow loopback connects only (local model probe may use loopback)."""
    nonlocal_create_connection_calls: list[object] = []
    nonlocal_connects: list[object] = []

    real_create_connection = socket.create_connection
    real_connect = socket.socket.connect

    def guarded_create_connection(address, *args, **kwargs):
        host = ""
        if isinstance(address, tuple) and address:
            host = str(address[0])
        if host not in {"127.0.0.1", "::1", "localhost"}:
            nonlocal_create_connection_calls.append((address, args, kwargs))
            raise AssertionError(f"Outbound network access attempted via socket.create_connection to {address!r}")
        return real_create_connection(address, *args, **kwargs)

    def guarded_connect(self, address):  # noqa: ANN001
        host = ""
        if isinstance(address, tuple) and address:
            host = str(address[0])
        if host not in {"127.0.0.1", "::1", "localhost"}:
            nonlocal_connects.append(address)
            raise AssertionError(f"Outbound/non-local network access attempted to {address!r}")
        return real_connect(self, address)

    monkeypatch.setattr(socket, "create_connection", guarded_create_connection)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)

    # Guard requests if present.
    try:
        import requests.sessions  # type: ignore

        def guarded_request(self, method, url, *args, **kwargs):  # noqa: ANN001
            from urllib.parse import urlsplit

            host = (urlsplit(url).hostname or "").lower()
            if host not in {"127.0.0.1", "::1", "localhost"}:
                raise AssertionError(f"Outbound network access attempted via requests to {url!r}")
            raise AssertionError(f"Unexpected requests call to local URL {url!r}")

        monkeypatch.setattr(requests.sessions.Session, "request", guarded_request)
    except Exception:
        pass

    # The test asserts these stay empty (no non-local outbound attempts).
    return nonlocal_create_connection_calls


@pytest.fixture()
def empty_db_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    calls = _guard_no_outbound_network(monkeypatch)
    db_path = tmp_path / "empty.db"
    app = create_app(
        {
            "TESTING": True,
            "GROUND_TRUTH_DB": str(db_path),
            "GROUND_TRUTH_MODEL_URL": "http://127.0.0.1:9",
            "GROUND_TRUTH_MODEL_NAME": "test-model",
        }
    )
    return app, db_path, calls


@pytest.fixture()
def populated_db_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    calls = _guard_no_outbound_network(monkeypatch)
    db_path = tmp_path / "populated.db"
    conn = connect(db_path)
    init_schema(conn)

    txt = tmp_path / "water.txt"
    txt.write_text(
        "Safe water storage is critical. Store one gallon per person per day. "
        "Boil water for one minute to make it safer to drink.",
        encoding="utf-8",
    )
    md = tmp_path / "first-aid.md"
    md.write_text(
        "# First Aid\n\n"
        "## Bleeding\n\n"
        "Apply direct pressure with a clean cloth to stop bleeding.\n\n"
        "## Burns\n\n"
        "Cool burns with cool running water for several minutes.\n",
        encoding="utf-8",
    )
    txt_id = ingest_file(conn, txt, title="Water Guide")
    md_id = ingest_file(conn, md, title="First Aid Guide")
    conn.close()

    app = create_app(
        {
            "TESTING": True,
            "GROUND_TRUTH_DB": str(db_path),
            "GROUND_TRUTH_MODEL_URL": "http://127.0.0.1:9",
            "GROUND_TRUTH_MODEL_NAME": "test-model",
        }
    )
    return app, db_path, calls, {"txt_id": txt_id, "md_id": md_id, "txt": txt, "md": md}


def _assert_no_outbound(calls: list[object]) -> None:
    assert calls == []


# --- Dashboard / health -----------------------------------------------------


def test_dashboard_empty_db(empty_db_app):
    app, db_path, calls = empty_db_app
    client = app.test_client()

    resp = client.get("/")

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Ground Truth" in body
    assert "System readiness" in body
    assert "Internet / sync" in body
    assert "Local model runtime" in body
    assert "Radio / SDR hardware" in body
    assert "Documents" in body
    assert "Chunks" in body
    # Empty DB counts.
    assert ">0<" in body
    # DB file was created on request.
    assert db_path.exists()
    _assert_no_outbound(calls)


def test_dashboard_populated_db(populated_db_app):
    app, _db_path, calls, ids = populated_db_app
    client = app.test_client()

    resp = client.get("/")

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Documents" in body
    assert "Chunks" in body
    # 2 documents ingested.
    assert ">2<" in body
    _assert_no_outbound(calls)


def test_health_empty_db(empty_db_app):
    app, _db_path, calls = empty_db_app
    client = app.test_client()

    resp = client.get("/health")

    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}
    _assert_no_outbound(calls)


# --- Library ----------------------------------------------------------------


def test_library_empty_db(empty_db_app):
    app, _db_path, calls = empty_db_app
    client = app.test_client()

    resp = client.get("/library")

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Library" in body
    assert "No documents in the library yet" in body
    _assert_no_outbound(calls)


def test_library_populated_db(populated_db_app):
    app, _db_path, calls, ids = populated_db_app
    client = app.test_client()

    resp = client.get("/library")

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Water Guide" in body
    assert "First Aid Guide" in body
    assert str(ids["txt"].name) in body or "water.txt" in body
    assert f"/document/{ids['txt_id']}" in body
    assert f"/document/{ids['md_id']}" in body
    _assert_no_outbound(calls)


# --- Document detail --------------------------------------------------------


def test_document_detail_populated_db(populated_db_app):
    app, _db_path, calls, ids = populated_db_app
    client = app.test_client()

    resp = client.get(f"/document/{ids['md_id']}")

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "First Aid Guide" in body
    assert "first-aid.md" in body
    # Chunk content / section labels.
    assert "Bleeding" in body
    assert "Apply direct pressure" in body
    assert "chunk" in body.lower()
    _assert_no_outbound(calls)


def test_document_detail_txt_has_chunks(populated_db_app):
    app, _db_path, calls, ids = populated_db_app
    client = app.test_client()

    resp = client.get(f"/document/{ids['txt_id']}")

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Water Guide" in body
    assert "Safe water storage" in body
    assert "water.txt" in body
    _assert_no_outbound(calls)


def test_document_404_empty_db(empty_db_app):
    app, _db_path, calls = empty_db_app
    client = app.test_client()

    resp = client.get("/document/99999")

    assert resp.status_code == 404
    body = resp.get_data(as_text=True)
    assert "Not found" in body
    _assert_no_outbound(calls)


def test_document_404_populated_db(populated_db_app):
    app, _db_path, calls, _ids = populated_db_app
    client = app.test_client()

    resp = client.get("/document/99999")

    assert resp.status_code == 404
    _assert_no_outbound(calls)


# --- Search -----------------------------------------------------------------


def test_search_no_query_empty_db(empty_db_app):
    app, _db_path, calls = empty_db_app
    client = app.test_client()

    resp = client.get("/search")

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Search" in body
    assert "Enter a query" in body
    _assert_no_outbound(calls)


def test_search_no_query_populated_db(populated_db_app):
    app, _db_path, calls, _ids = populated_db_app
    client = app.test_client()

    resp = client.get("/search?q=")

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Enter a query" in body
    _assert_no_outbound(calls)


def test_search_with_results_populated_db(populated_db_app):
    app, _db_path, calls, ids = populated_db_app
    client = app.test_client()

    resp = client.get("/search?q=water+boil")

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Water Guide" in body
    assert "water" in body.lower()
    # Citation / link to document.
    assert f"/document/{ids['txt_id']}" in body
    # Mode shown.
    assert "Mode:" in body
    assert "keyword" in body.lower()
    _assert_no_outbound(calls)


def test_search_no_results_populated_db(populated_db_app):
    app, _db_path, calls, _ids = populated_db_app
    client = app.test_client()

    resp = client.get("/search?q=xylophone+zzzzzz")

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "No results found" in body
    assert "xylophone zzzzzz" in body
    _assert_no_outbound(calls)


def test_search_empty_db_no_results(empty_db_app):
    app, _db_path, calls = empty_db_app
    client = app.test_client()

    resp = client.get("/search?q=water")

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "No results found" in body
    _assert_no_outbound(calls)


def test_search_shows_section_citation(populated_db_app):
    app, _db_path, calls, ids = populated_db_app
    client = app.test_client()

    resp = client.get("/search?q=bleeding+pressure")

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "First Aid Guide" in body
    # Section label surfaced.
    assert "Bleeding" in body
    assert f"/document/{ids['md_id']}" in body
    _assert_no_outbound(calls)


# --- Chat -------------------------------------------------------------------


def test_chat_get_empty_db(empty_db_app):
    app, _db_path, calls = empty_db_app
    client = app.test_client()

    resp = client.get("/chat")

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Ask the local library" in body
    assert "No cloud fallback" in body
    assert "Question" in body
    # No answer block yet.
    assert "Model unavailable" not in body
    _assert_no_outbound(calls)


def test_chat_get_populated_db(populated_db_app):
    app, _db_path, calls, _ids = populated_db_app
    client = app.test_client()

    resp = client.get("/chat")

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Ask the local library" in body
    _assert_no_outbound(calls)


def test_chat_post_empty_question(empty_db_app):
    app, _db_path, calls = empty_db_app
    client = app.test_client()

    resp = client.post("/chat", data={"question": "   "})

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Enter a question" in body
    _assert_no_outbound(calls)


def test_chat_post_no_model_empty_db(empty_db_app):
    app, _db_path, calls = empty_db_app
    client = app.test_client()

    resp = client.post("/chat", data={"question": "How do I store water?"})

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    # No sources in empty DB -> no_sources is the right status.
    # Either no_sources (no docs) or model_unavailable would be defensible;
    # with an empty DB there are no sources, so chat returns no_sources.
    assert "no_sources" in body
    assert "No relevant sources" in body or "no relevant sources" in body.lower()
    _assert_no_outbound(calls)


def test_chat_post_no_model_populated_db(populated_db_app):
    app, _db_path, calls, ids = populated_db_app
    client = app.test_client()

    resp = client.post("/chat", data={"question": "water boil"})

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    # Sources exist but model is unreachable (port 9) -> model_unavailable.
    assert "model_unavailable" in body
    assert "Model unavailable - no cloud fallback" in body
    assert "no cloud fallback" in body.lower()
    # Should not show fabricated answer.
    assert "Boil water for at least" not in body
    _assert_no_outbound(calls)


def test_chat_post_no_model_shows_no_fabricated_citations(populated_db_app):
    app, _db_path, calls, _ids = populated_db_app
    client = app.test_client()

    resp = client.post("/chat", data={"question": "water storage"})

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "model_unavailable" in body
    # No citations should be presented as supporting an answer when model is unavailable.
    assert "Citations" in body
    assert "No citations" in body
    _assert_no_outbound(calls)


# --- App factory / DB creation ---------------------------------------------


def test_app_creates_db_and_schema_on_first_request(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    calls = _guard_no_outbound_network(monkeypatch)
    db_path = tmp_path / "nested" / "dir" / "ground_truth.db"
    assert not db_path.exists()

    app = create_app(
        {
            "TESTING": True,
            "GROUND_TRUTH_DB": str(db_path),
            "GROUND_TRUTH_MODEL_URL": "http://127.0.0.1:9",
            "GROUND_TRUTH_MODEL_NAME": "test-model",
        }
    )
    client = app.test_client()

    # First request should create DB + schema.
    resp = client.get("/")
    assert resp.status_code == 200
    assert db_path.exists()

    # Subsequent routes also work on the same DB.
    resp2 = client.get("/library")
    assert resp2.status_code == 200
    _assert_no_outbound(calls)


def test_config_from_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    calls = _guard_no_outbound_network(monkeypatch)
    db_path = tmp_path / "env.db"
    monkeypatch.setenv("GROUND_TRUTH_DB", str(db_path))
    monkeypatch.setenv("GROUND_TRUTH_MODEL_URL", "http://127.0.0.1:9999/")
    monkeypatch.setenv("GROUND_TRUTH_MODEL_NAME", "my-local-model")

    # Import fresh config load via app factory with no overrides.
    app = create_app({"TESTING": True})
    assert app.config["GROUND_TRUTH_DB"] == str(db_path)
    assert app.config["GROUND_TRUTH_MODEL_URL"] == "http://127.0.0.1:9999"
    assert app.config["GROUND_TRUTH_MODEL_NAME"] == "my-local-model"

    resp = app.test_client().get("/health")
    assert resp.status_code == 200
    _assert_no_outbound(calls)
