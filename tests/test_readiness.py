"""Readiness check tests.

Each check must return unavailable/unknown (not raise) when nothing is present.
Checks must be fast, time-bounded, and local-only.
"""

from __future__ import annotations

import socket

from ground_truth.readiness import (
    ReadinessCheck,
    check_internet_sync,
    check_model_runtime,
    check_radio_hardware,
    run_readiness_checks,
)


def test_internet_sync_unconfigured_is_unavailable_without_network(monkeypatch):
    def guarded_create_connection(*args, **kwargs):
        raise AssertionError("Outbound network access attempted")

    monkeypatch.setattr(socket, "create_connection", guarded_create_connection)
    monkeypatch.delenv("GROUND_TRUTH_SYNC_ENDPOINT", raising=False)

    result = check_internet_sync(sync_endpoint="")

    assert isinstance(result, ReadinessCheck)
    assert result.name == "Internet / sync"
    assert result.ok is False
    assert result.state == "unavailable"
    assert "offline" in result.detail.lower()
    assert "configured" in result.detail.lower()


def test_internet_sync_configured_is_unknown_without_network_probe(monkeypatch):
    def guarded_create_connection(*args, **kwargs):
        raise AssertionError("Outbound network access attempted")

    monkeypatch.setattr(socket, "create_connection", guarded_create_connection)

    result = check_internet_sync(sync_endpoint="https://example.invalid/resources")

    assert result.ok is False
    assert result.state == "unknown"
    assert "not probed" in result.detail.lower()
    assert "never blocks" in result.detail.lower()


def test_model_runtime_unavailable_when_port_closed(monkeypatch):
    # Force connect_ex to report closed.
    class FakeSocket:
        def settimeout(self, timeout):  # noqa: ANN001
            self.timeout = timeout

        def connect_ex(self, address):  # noqa: ANN001
            return 111

        def close(self):
            return None

    monkeypatch.setattr(socket, "socket", lambda *a, **k: FakeSocket())

    result = check_model_runtime(host="127.0.0.1", port=9, timeout=0.01)

    assert result.name == "Local model runtime"
    assert result.ok is False
    assert result.state == "unavailable"
    assert "127.0.0.1:9" in result.detail
    assert "library" in result.detail.lower()


def test_model_runtime_available_when_port_open(monkeypatch):
    class FakeSocket:
        def settimeout(self, timeout):  # noqa: ANN001
            self.timeout = timeout

        def connect_ex(self, address):  # noqa: ANN001
            return 0

        def close(self):
            return None

    monkeypatch.setattr(socket, "socket", lambda *a, **k: FakeSocket())

    result = check_model_runtime(host="127.0.0.1", port=11434, timeout=0.01)

    assert result.ok is True
    assert result.state == "available"
    assert "responding" in result.detail.lower()


def test_model_runtime_exception_returns_unknown(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("socket broken")

    monkeypatch.setattr(socket, "socket", boom)

    result = check_model_runtime(host="127.0.0.1", port=11434, timeout=0.01)

    assert result.ok is False
    assert result.state == "unknown"
    assert "could not be determined" in result.detail.lower()


def test_radio_hardware_unavailable_when_no_devices(monkeypatch, tmp_path):
    # Point globbing to an empty temp dir by monkeypatching Path in module.
    import ground_truth.readiness as readiness

    class FakePath:
        def __init__(self, name):
            self.name = str(name)

        def exists(self):
            return False

        def glob(self, pattern):  # noqa: ANN001
            return []

    # Make /dev look empty/non-matching.
    monkeypatch.setattr(readiness, "_iter_radio_device_paths", lambda: [])

    result = check_radio_hardware()

    assert result.name == "Radio / SDR hardware"
    assert result.ok is False
    assert result.state == "unavailable"
    assert "no radio or sdr device" in result.detail.lower()


def test_radio_hardware_available_when_device_present(monkeypatch):
    import ground_truth.readiness as readiness
    from pathlib import Path

    fake = Path("/dev/ttyUSB0")
    monkeypatch.setattr(readiness, "_iter_radio_device_paths", lambda: [fake])

    real_exists = Path.exists

    def fake_exists(self):
        if str(self) == "/dev/ttyUSB0":
            return True
        return real_exists(self)

    monkeypatch.setattr(Path, "exists", fake_exists)

    result = check_radio_hardware()

    assert result.ok is True
    assert result.state == "available"
    assert "/dev/ttyUSB0" in result.detail


def test_radio_hardware_exception_returns_unknown(monkeypatch):
    import ground_truth.readiness as readiness

    def boom():
        raise RuntimeError("probe failed")

    monkeypatch.setattr(readiness, "_iter_radio_device_paths", boom)

    result = check_radio_hardware()

    assert result.ok is False
    assert result.state == "unknown"
    assert "could not be determined" in result.detail.lower()


def test_run_readiness_checks_is_exception_safe():
    def bad_check():
        raise ValueError("boom")

    results = run_readiness_checks([bad_check])

    assert len(results) == 1
    assert results[0].ok is False
    assert results[0].state == "unknown"
    assert "boom" not in results[0].detail.lower()
    assert "failed safely" in results[0].detail.lower()
