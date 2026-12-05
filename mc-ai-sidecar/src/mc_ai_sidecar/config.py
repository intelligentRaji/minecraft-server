"""Environment-driven settings for mc-ai-sidecar."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class SidecarSettings(BaseSettings):
    """Runtime settings loaded from container environment variables."""

    model_config = SettingsConfigDict(env_prefix="", extra="ignore")

    ai_sidecar_token: str = Field(default="", description="Shared bearer/header token for internal mod requests.")
    sidecar_db_path: Path = Field(default=Path("/app/data/sidecar.db"), description="Path to SQLite sidecar database.")
    embedding_model: str = Field(
        default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        description="FastEmbed ONNX model identifier.",
    )
    embedding_dimensions: int = Field(default=384, ge=1, description="Vector dimensions for sqlite-vec tables.")
    fastembed_cache_path: str | None = Field(default=None, description="Optional cache dir for FastEmbed ONNX files.")

    issue_cooldown_seconds: int = Field(default=60, ge=0, description="Per-player cooldown between /issue requests.")
    issue_daily_limit: int = Field(default=5, ge=1, description="Max created issues per player per 24 hours.")
    issue_global_hourly_limit: int = Field(default=20, ge=1, description="Max created issues server-wide per hour.")
    rate_limit_max_players: int = Field(default=1000, ge=1, description="Max distinct players tracked in TTLCache.")
    issue_include_coords: bool = Field(default=False, description="Whether player XYZ coords may be included.")
    issue_comment_on_duplicate: bool = Field(default=True, description="Whether to comment on duplicate GitHub issues.")
    issue_sync_interval_minutes: int = Field(default=15, ge=1, description="Periodic GitHub issue sync interval.")
