"""Direct unit tests for SidecarSettings defaults, env loading, and numeric bounds."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from mc_ai_sidecar.config import SidecarSettings


def test_settings_defaults_are_well_formed() -> None:
    settings = SidecarSettings()

    assert settings.ai_sidecar_token == "", f"Expected empty default token, got {settings.ai_sidecar_token!r}"
    assert settings.sidecar_db_path == Path("/app/data/sidecar.db"), (
        f"Unexpected default DB path: {settings.sidecar_db_path}"
    )
    assert settings.embedding_model == "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    assert settings.embedding_dimensions == 384
    assert settings.fastembed_cache_path is None
    assert settings.issue_cooldown_seconds == 60
    assert settings.issue_daily_limit == 5
    assert settings.issue_global_hourly_limit == 20
    assert settings.rate_limit_max_players == 1000
    assert settings.issue_include_coords is False
    assert settings.issue_comment_on_duplicate is True
    assert settings.issue_sync_interval_minutes == 15


def test_settings_reads_environment_variable_overrides(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    db_file = tmp_path / "custom.db"
    monkeypatch.setenv("AI_SIDECAR_TOKEN", "env-secret")
    monkeypatch.setenv("SIDECAR_DB_PATH", str(db_file))
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "128")
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", "/tmp/cache")
    monkeypatch.setenv("ISSUE_COOLDOWN_SECONDS", "0")
    monkeypatch.setenv("ISSUE_DAILY_LIMIT", "10")
    monkeypatch.setenv("ISSUE_GLOBAL_HOURLY_LIMIT", "50")
    monkeypatch.setenv("RATE_LIMIT_MAX_PLAYERS", "250")
    monkeypatch.setenv("ISSUE_INCLUDE_COORDS", "true")
    monkeypatch.setenv("ISSUE_COMMENT_ON_DUPLICATE", "false")
    monkeypatch.setenv("ISSUE_SYNC_INTERVAL_MINUTES", "30")

    settings = SidecarSettings()

    assert settings.ai_sidecar_token == "env-secret", f"Expected env token override, got {settings.ai_sidecar_token!r}"
    assert settings.sidecar_db_path == db_file, f"Expected {db_file}, got {settings.sidecar_db_path}"
    assert settings.embedding_dimensions == 128
    assert settings.fastembed_cache_path == "/tmp/cache"
    assert settings.issue_cooldown_seconds == 0
    assert settings.issue_daily_limit == 10
    assert settings.issue_global_hourly_limit == 50
    assert settings.rate_limit_max_players == 250
    assert settings.issue_include_coords is True
    assert settings.issue_comment_on_duplicate is False
    assert settings.issue_sync_interval_minutes == 30


def test_settings_ignores_unrelated_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UNRELATED_FUTURE_FLAG", "ignored")

    settings = SidecarSettings()

    assert not hasattr(settings, "unrelated_future_flag"), "Extra env vars should be ignored without attaching fields"


@pytest.mark.parametrize(
    ("env_var", "invalid_value"),
    [
        ("EMBEDDING_DIMENSIONS", "0"),
        ("ISSUE_COOLDOWN_SECONDS", "-1"),
        ("ISSUE_DAILY_LIMIT", "0"),
        ("ISSUE_GLOBAL_HOURLY_LIMIT", "0"),
        ("RATE_LIMIT_MAX_PLAYERS", "0"),
        ("ISSUE_CLOSED_WINDOW_DAYS", "0"),
        ("ISSUE_SEARCH_TOP_K", "0"),
        ("ISSUE_SYNC_INTERVAL_MINUTES", "0"),
    ],
)
def test_settings_rejects_out_of_range_numeric_bounds(
    monkeypatch: pytest.MonkeyPatch,
    env_var: str,
    invalid_value: str,
) -> None:
    monkeypatch.setenv(env_var, invalid_value)

    with pytest.raises(ValidationError):
        SidecarSettings()
