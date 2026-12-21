"""Runtime settings, read once from environment variables."""

import os
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class Settings:
    """Service configuration.

    Attributes:
        project_id: GCP project that runs BigQuery jobs and Gemini (Agent Platform) calls.
        model: Gemini model ID used by every agent.
        environment: Deployment stage, e.g. ``local``, ``staging`` or ``prod``.
        max_bytes_billed: Hard cap on bytes a single BigQuery query may scan.
    """

    project_id: str
    model: str
    environment: str
    max_bytes_billed: int


@lru_cache
def get_settings() -> Settings:
    """Build settings from the environment (cached for the process lifetime)."""
    return Settings(
        project_id=os.getenv("GOOGLE_CLOUD_PROJECT", ""),
        # `or` also covers MODEL_NAME being set but empty (e.g. an unset CI variable).
        model=os.getenv("MODEL_NAME") or "gemini-3.8-flash",
        environment=os.getenv("APP_ENV", "local"),
        # 2 GB is plenty for the public dataset and keeps a runaway query cheap.
        max_bytes_billed=int(os.getenv("MAX_BYTES_BILLED", str(2 * 1024**3))),
    )
