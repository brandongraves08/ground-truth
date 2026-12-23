"""Startup/offline tests for the Ground Truth app shell.

These tests prove the app starts and serves the dashboard with no services present
and without attempting outbound network connections.
"""

from __future__ import annotations

import socket

from ground_truth.app import create_app


def test_app_starts_and_dashboard_renders_offline(monkeypatch):
    """App starts and GET / is 200 with services absent, no outbound network attempted."""
    create_connection_calls: list[object] = []
    nonlocal_connects: list[object] = []

    real_create_connection = socket.create_connection

    def guarded_create_connection(*args, **kwargs):
        create_connection_calls.append((args, kwargs))
        raise AssertionError("Outbound network access attempted via socket.create_connection")

    real_connect = socket.socket.connect

    def guarded_connect(self, address):  # noqa: ANN001
        # Allow local loopback probes only; block anything else.
        host = ""
        if isinstance(address, tuple) and address:
            host = str(address[0])
        if host not in {"127.0.0.1", "::1", "localhost"}:
            nonlocal_connects.append(address)
            raise AssertionError(f"Outbound/non-local network access attempted to {address!r}")
        return real_connect(self, address)

    monkeypatch.setattr(socket, "create_connection", guarded_create_connection)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)

    # If requests is present, guard its common entry point too.
    try:
        import requests.sessions  # type: ignore

        def guarded_request(self, *args, **kwargs):  # noqa: ANN001
            raise AssertionError("Outbound network access attempted via requests")

        monkeypatch.setattr(requests.sessions.Session, "request", guarded_request)
    except Exception:
        pass

    app = create_app(
        {
            "TESTING": True,
            "GROUND_TRUTH_SYNC_ENDPOINT": "",
            "GROUND_TRUTH_MODEL_HOST": "127.0.0.1",
            "GROUND_TRUTH_MODEL_PORT": 9,  # closed local port; no service present
        }
    )
    client = app.test_client()

    response = client.get("/")

    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Ground Truth" in body
    assert "System readiness" in body
    assert "Internet / sync" in body
    assert "Local model runtime" in body
    assert "Radio / SDR hardware" in body
    assert create_connection_calls == []
    assert nonlocal_connects == []


def test_health_endpoint_offline(monkeypatch):
    """A local health endpoint responds without network access."""
    def guarded_create_connection(*args, **kwargs):
        raise AssertionError("Outbound network access attempted via socket.create_connection")

    monkeypatch.setattr(socket, "create_connection", guarded_create_connection)

    app = create_app({"TESTING": True, "GROUND_TRUTH_MODEL_PORT": 9})
    client = app.test_client()
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}
