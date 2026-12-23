"""Configuration for Ground Truth web app.

All configuration comes from environment variables (or explicit overrides passed
to create_app). No other configuration sources.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_DB_PATH = "instance/ground_truth.db"
DEFAULT_MODEL_URL = "http://127.0.0.1:8080"
DEFAULT_MODEL_NAME = "local-model"


@dataclass(frozen=True)
class Config:
    """Resolved runtime configuration."""

    db_path: str
    model_url: str
    model_name: str

    @property
    def db_path_path(self) -> Path:
        return Path(self.db_path)


def load_config(overrides: dict | None = None) -> Config:
    """Load config from environment, with optional explicit overrides.

    Supported override keys:
    - GROUND_TRUTH_DB / db_path
    - GROUND_TRUTH_MODEL_URL / model_url
    - GROUND_TRUTH_MODEL_NAME / model_name
    """
    overrides = overrides or {}

    db_path = (
        overrides.get("GROUND_TRUTH_DB")
        or overrides.get("db_path")
        or os.environ.get("GROUND_TRUTH_DB")
        or DEFAULT_DB_PATH
    )
    model_url = (
        overrides.get("GROUND_TRUTH_MODEL_URL")
        or overrides.get("model_url")
        or os.environ.get("GROUND_TRUTH_MODEL_URL")
        or DEFAULT_MODEL_URL
    )
    model_name = (
        overrides.get("GROUND_TRUTH_MODEL_NAME")
        or overrides.get("model_name")
        or os.environ.get("GROUND_TRUTH_MODEL_NAME")
        or DEFAULT_MODEL_NAME
    )

    return Config(
        db_path=str(db_path),
        model_url=str(model_url).rstrip("/"),
        model_name=str(model_name),
    )
