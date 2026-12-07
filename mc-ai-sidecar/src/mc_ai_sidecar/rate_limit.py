"""SQLite-persisted rate limiting and AI quota protection."""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from mc_ai_sidecar.db import SidecarDatabase

SECONDS_PER_HOUR = 3600.0
SECONDS_PER_DAY = 86400.0

EVENT_REQUEST = "request"
EVENT_AI_REQUEST = "ai_request"
EVENT_ISSUE_CREATED = "issue_created"


@dataclass(frozen=True)
class RateLimitResult:
    """Outcome of a cooldown or quota check."""

    allowed: bool
    reason: str | None = None
    retry_after_seconds: int | None = None


def _check_window_limit(
    timestamps: Sequence[float],
    *,
    limit: int,
    window_seconds: float,
    now: float,
    reason: str,
) -> RateLimitResult | None:
    """Return a denial RateLimitResult if timestamps reached limit within window_seconds, else None."""
    if len(timestamps) < limit:
        return None
    retry_after = max(1, math.ceil((timestamps[0] + window_seconds) - now))
    return RateLimitResult(allowed=False, reason=reason, retry_after_seconds=retry_after)


class SidecarRateLimiter:
    """Enforces SQLite-backed per-player cooldowns, pre-AI request quotas, and GitHub issue creation caps."""

    def __init__(
        self,
        *,
        db: SidecarDatabase,
        cooldown_seconds: int,
        daily_limit: int,
        global_hourly_limit: int,
        daily_request_limit: int = 10,
        global_hourly_request_limit: int = 30,
        global_daily_request_limit: int = 100,
        timer: Callable[[], float] = time.time,
    ) -> None:
        self._db = db
        self._cooldown_seconds = cooldown_seconds
        self._daily_limit = daily_limit
        self._global_hourly_limit = global_hourly_limit
        self._daily_request_limit = daily_request_limit
        self._global_hourly_request_limit = global_hourly_request_limit
        self._global_daily_request_limit = global_daily_request_limit
        self._timer = timer

    def check_cooldown(self, player_uuid: str) -> RateLimitResult:
        """Return whether the player is outside their request cooldown window."""
        if self._cooldown_seconds <= 0:
            return RateLimitResult(allowed=True)
        now = self._timer()
        latest = self._db.get_latest_usage_timestamp(
            player_uuid,
            EVENT_REQUEST,
            after=now - self._cooldown_seconds,
        )
        if latest is not None:
            retry_after = max(1, math.ceil((latest + self._cooldown_seconds) - now))
            return RateLimitResult(
                allowed=False,
                reason=f"Please wait {retry_after}s before submitting another report.",
                retry_after_seconds=retry_after,
            )
        return RateLimitResult(allowed=True)

    def record_request(self, player_uuid: str) -> None:
        """Start the per-player cooldown window after accepting a request."""
        if self._cooldown_seconds <= 0:
            return
        self._db.record_usage_event(player_uuid, EVENT_REQUEST, created_at=self._timer())

    def check_ai_quota(self, player_uuid: str) -> RateLimitResult:
        """Check pre-AI global daily/hourly and per-player daily request quotas."""
        now = self._timer()
        checks = (
            (
                self._db.list_global_usage_timestamps(EVENT_AI_REQUEST, after=now - SECONDS_PER_DAY),
                self._global_daily_request_limit,
                SECONDS_PER_DAY,
                "Server-wide daily AI issue triage limit reached. Please try again later.",
            ),
            (
                self._db.list_global_usage_timestamps(EVENT_AI_REQUEST, after=now - SECONDS_PER_HOUR),
                self._global_hourly_request_limit,
                SECONDS_PER_HOUR,
                "Server-wide hourly AI issue triage limit reached. Please try again later.",
            ),
            (
                self._db.list_player_usage_timestamps(player_uuid, EVENT_AI_REQUEST, after=now - SECONDS_PER_DAY),
                self._daily_request_limit,
                SECONDS_PER_DAY,
                f"Daily /issue request limit ({self._daily_request_limit}/24h) reached.",
            ),
        )
        for timestamps, limit, window_seconds, reason in checks:
            denied = _check_window_limit(
                timestamps,
                limit=limit,
                window_seconds=window_seconds,
                now=now,
                reason=reason,
            )
            if denied is not None:
                return denied
        return RateLimitResult(allowed=True)

    def record_ai_request(self, player_uuid: str) -> None:
        """Record a request reaching Gemini AI against player daily and global hourly/daily caps."""
        self._db.record_usage_event(player_uuid, EVENT_AI_REQUEST, created_at=self._timer())

    def check_create_quota(self, player_uuid: str) -> RateLimitResult:
        """Check whether creating a new issue is within per-player daily and global hourly limits."""
        now = self._timer()
        checks = (
            (
                self._db.list_global_usage_timestamps(EVENT_ISSUE_CREATED, after=now - SECONDS_PER_HOUR),
                self._global_hourly_limit,
                SECONDS_PER_HOUR,
                "Server-wide hourly issue creation limit reached. Please try again later.",
            ),
            (
                self._db.list_player_usage_timestamps(player_uuid, EVENT_ISSUE_CREATED, after=now - SECONDS_PER_DAY),
                self._daily_limit,
                SECONDS_PER_DAY,
                f"Daily issue creation limit ({self._daily_limit}/24h) reached.",
            ),
        )
        for timestamps, limit, window_seconds, reason in checks:
            denied = _check_window_limit(
                timestamps,
                limit=limit,
                window_seconds=window_seconds,
                now=now,
                reason=reason,
            )
            if denied is not None:
                return denied
        return RateLimitResult(allowed=True)

    def record_created(self, player_uuid: str) -> None:
        """Record a newly created GitHub issue against daily player and global hourly quotas."""
        self._db.record_usage_event(player_uuid, EVENT_ISSUE_CREATED, created_at=self._timer())

    def prune_expired(self) -> int:
        """Remove expired usage events older than the maximum tracking window."""
        now = self._timer()
        retention = max(SECONDS_PER_DAY, float(self._cooldown_seconds))
        return self._db.prune_usage_events(older_than=now - retention)
