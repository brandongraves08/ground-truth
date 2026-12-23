"""Ground Truth Flask application shell.

The app must start with no network, no model runtime, and no radio hardware.
No network calls are made at import or startup.
"""

from __future__ import annotations

from flask import Flask, render_template

from ground_truth.readiness import run_readiness_checks


def create_app(config: dict | None = None) -> Flask:
    """Create and configure the Ground Truth Flask app."""
    app = Flask(
        __name__,
        template_folder="../../templates",
        static_folder="../../static",
    )
    app.config.update(
        SECRET_KEY="ground-truth-local-dev",
        GROUND_TRUTH_SYNC_ENDPOINT="",
        GROUND_TRUTH_MODEL_HOST="127.0.0.1",
        GROUND_TRUTH_MODEL_PORT=11434,
    )
    if config:
        app.config.update(config)

    @app.get("/")
    def dashboard() -> str:
        checks = run_readiness_checks()
        return render_template("dashboard.html", checks=checks)

    @app.get("/health")
    def health() -> dict[str, str]:
        # Local liveness endpoint; does not probe external services.
        return {"status": "ok"}

    return app


# Convenience for `flask --app ground_truth.app:app run`
app = create_app()
