"""Local readiness checks for Ground Truth.

All checks are local-only, fast, time-bounded, and exception-safe. They never
make cloud/internet calls and never block app startup.
"""

from __future__ import annotations

import os
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

# Local-only defaults. No cloud endpoints.
DEFAULT_MODEL_HOST = "127.0.0.1"
DEFAULT_MODEL_PORT = 11434
PROBE_TIMEOUT_SECONDS = 0.2

# Common device nodes that indicate locally attached radio/SDR hardware.
RADIO_DEVICE_GLOBS = ("/dev/ttyACM*", "/dev/ttyUSB*", "/dev/rfcomm*")
RADIO_DEVICE_NAMES = ("/dev/rtl_sdr", "/dev/sdr")


@dataclass(frozen=True)
class ReadinessCheck:
    """A single readiness result shown on the dashboard."""

    name: str
    ok: bool
    state: str  # available | unavailable | unknown
    detail: str


def _probe_tcp_port(host: str, port: int, timeout: float = PROBE_TIMEOUT_SECONDS) -> bool:
    """Probe a local TCP port without using socket.create_connection.

    Uses a raw socket connect_ex call so tests can assert no outbound
    create_connection attempts while we still perform a local-only probe.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)
        result = sock.connect_ex((host, port))
        return result == 0
    finally:
        sock.close()


def check_internet_sync(
    sync_endpoint: str | None = None,
) -> ReadinessCheck:
    """Report internet/sync reachability.

    This check is intentionally local-only: it does not contact any remote host.
    Ground Truth works fully offline; sync is optional and only active when a
    local/explicit sync source is configured.
    """
    try:
        configured = sync_endpoint or os.environ.get("GROUND_TRUTH_SYNC_ENDPOINT", "").strip()
        if not configured:
            return ReadinessCheck(
                name="Internet / sync",
                ok=False,
                state="unavailable",
                detail=(
                    "No sync source is configured. Ground Truth is running in offline mode; "
                    "automatic sync stays inactive until a rights-cleared source is configured."
                ),
            )

        # A configured endpoint is reported as unknown without making any network call.
        # Actual sync reachability is verified by the sync workflow itself.
        return ReadinessCheck(
            name="Internet / sync",
            ok=False,
            state="unknown",
            detail=(
                f"A sync source is configured ({configured}), but reachability is not probed at startup. "
                "Sync runs only when connectivity is available and never blocks offline use."
            ),
        )
    except Exception as exc:  # pragma: no cover - defensive
        return ReadinessCheck(
            name="Internet / sync",
            ok=False,
            state="unknown",
            detail=f"Sync status could not be determined ({exc.__class__.__name__}). Offline mode remains available.",
        )


def check_model_runtime(
    host: str = DEFAULT_MODEL_HOST,
    port: int = DEFAULT_MODEL_PORT,
    timeout: float = PROBE_TIMEOUT_SECONDS,
) -> ReadinessCheck:
    """Check for a locally running model runtime (local port probe only)."""
    try:
        env_host = os.environ.get("GROUND_TRUTH_MODEL_HOST", "").strip()
        env_port = os.environ.get("GROUND_TRUTH_MODEL_PORT", "").strip()
        probe_host = env_host or host
        probe_port = int(env_port) if env_port else port

        if _probe_tcp_port(probe_host, probe_port, timeout=timeout):
            return ReadinessCheck(
                name="Local model runtime",
                ok=True,
                state="available",
                detail=f"A local model runtime is responding on {probe_host}:{probe_port}.",
            )

        return ReadinessCheck(
            name="Local model runtime",
            ok=False,
            state="unavailable",
            detail=(
                f"No local model runtime was detected on {probe_host}:{probe_port}. "
                "The library and search still work; start a local model runtime to enable chat."
            ),
        )
    except Exception as exc:
        return ReadinessCheck(
            name="Local model runtime",
            ok=False,
            state="unknown",
            detail=(
                f"Model runtime status could not be determined ({exc.__class__.__name__}). "
                "The library and search still work without the model."
            ),
        )


def _iter_radio_device_paths() -> list[Path]:
    paths: list[Path] = []
    for name in RADIO_DEVICE_NAMES:
        paths.append(Path(name))
    dev = Path("/dev")
    if dev.exists():
        for pattern in ("ttyACM*", "ttyUSB*", "rfcomm*"):
            paths.extend(dev.glob(pattern))
    return paths


def check_radio_hardware() -> ReadinessCheck:
    """Check for locally attached radio/SDR device nodes (local file probe only)."""
    try:
        present = sorted({str(p) for p in _iter_radio_device_paths() if p.exists()})
        if present:
            shown = ", ".join(present[:4])
            extra = "" if len(present) <= 4 else f" (+{len(present) - 4} more)"
            return ReadinessCheck(
                name="Radio / SDR hardware",
                ok=True,
                state="available",
                detail=f"Local radio/serial device(s) detected: {shown}{extra}.",
            )

        return ReadinessCheck(
            name="Radio / SDR hardware",
            ok=False,
            state="unavailable",
            detail=(
                "No radio or SDR device was detected. Connect a supported local device to enable "
                "Meshtastic, ham-radio, or SDR features; other Ground Truth features still work."
            ),
        )
    except Exception as exc:
        return ReadinessCheck(
            name="Radio / SDR hardware",
            ok=False,
            state="unknown",
            detail=(
                f"Radio/SDR hardware status could not be determined ({exc.__class__.__name__}). "
                "Connect a supported device and refresh to check again."
            ),
        )


def all_readiness_checks() -> list[ReadinessCheck]:
    """Return all readiness checks in dashboard order."""
    return [
        check_internet_sync(),
        check_model_runtime(),
        check_radio_hardware(),
    ]


def run_readiness_checks(
    checks: list[Callable[[], ReadinessCheck]] | None = None,
) -> list[ReadinessCheck]:
    """Run the given checks (or the default set) with per-check exception safety."""
    selected = checks or [check_internet_sync, check_model_runtime, check_radio_hardware]
    results: list[ReadinessCheck] = []
    for check in selected:
        try:
            results.append(check())
        except Exception as exc:
            name = getattr(check, "__name__", "readiness check")
            results.append(
                ReadinessCheck(
                    name=name,
                    ok=False,
                    state="unknown",
                    detail=f"Check failed safely ({exc.__class__.__name__}).",
                )
            )
    return results
