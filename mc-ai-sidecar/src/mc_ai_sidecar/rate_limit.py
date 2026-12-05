"""In-memory TTLCache rate limiting and quota protection."""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from cachetools import TTLCache

SECONDS_PER_HOUR = 3600.0
SECONDS_PER_DAY = 86400.0

type TimestampHistory = list[float]


@dataclass(frozen=True)
class RateLimitResult:
    """Outcome of a cooldown or quota check."""

    allowed: bool
    reason: str | None = None
    retry_after_seconds: int | None = None


class SidecarRateLimiter:
    """Enforces per-player cooldowns, per-player daily caps, and a global hourly creation cap."""

    def __init__(
        self,
        *,
        cooldown_seconds: int,
        daily_limit: int,
        global_hourly_limit: int,
        max_players: int,
        timer: Callable[[], float] = time.monotonic,
    ) -> None:
        self._cooldown_seconds = cooldown_seconds
        self._daily_limit = daily_limit
        self._global_hourly_limit = global_hourly_limit
        self._timer = timer

        self._cooldowns: TTLCache[str, float] = TTLCache(
            maxsize=max_players,
            ttl=max(cooldown_seconds, 1),
            timer=timer,
        )
        self._daily_counts: TTLCache[str, TimestampHistory] = TTLCache(
            maxsize=max_players,
            ttl=SECONDS_PER_DAY,
            timer=timer,
        )
        self._global_hourly: deque[float] = deque()

    def check_cooldown(self, player_uuid: str) -> RateLimitResult:
        """Return whether the player is outside their request cooldown window."""
        if self._cooldown_seconds <= 0:
            return RateLimitResult(allowed=True)
        now = self._timer()
        expires_at = self._cooldowns.get(player_uuid)
        if expires_at is not None and expires_at > now:
            retry_after = max(1, math.ceil(expires_at - now))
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
        self._cooldowns[player_uuid] = self._timer() + self._cooldown_seconds

    def check_create_quota(self, player_uuid: str) -> RateLimitResult:
        """Check whether creating a new issue is within per-player daily and global hourly limits."""
        now = self._timer()
        self._prune_global(now)
        if len(self._global_hourly) >= self._global_hourly_limit:
            oldest = self._global_hourly[0]
            retry_after = max(1, math.ceil((oldest + SECONDS_PER_HOUR) - now))
            return RateLimitResult(
                allowed=False,
                reason="Server-wide hourly issue creation limit reached. Please try again later.",
                retry_after_seconds=retry_after,
            )

        player_timestamps = self._active_player_timestamps(player_uuid, now)
        if len(player_timestamps) >= self._daily_limit:
            oldest = player_timestamps[0]
            retry_after = max(1, math.ceil((oldest + SECONDS_PER_DAY) - now))
            return RateLimitResult(
                allowed=False,
                reason=f"Daily issue creation limit ({self._daily_limit}/24h) reached.",
                retry_after_seconds=retry_after,
            )
        return RateLimitResult(allowed=True)

    def record_created(self, player_uuid: str) -> None:
        """Record a newly created GitHub issue against daily player and global hourly quotas."""
        now = self._timer()
        self._prune_global(now)
        self._global_hourly.append(now)

        timestamps = self._active_player_timestamps(player_uuid, now)
        timestamps.append(now)
        self._daily_counts[player_uuid] = timestamps

    def _active_player_timestamps(self, player_uuid: str, now: float) -> TimestampHistory:
        cutoff = now - SECONDS_PER_DAY
        existing = self._daily_counts.get(player_uuid)
        if not existing:
            return []
        active = [ts for ts in existing if ts > cutoff]
        if not active:
            self._daily_counts.pop(player_uuid, None)
        elif len(active) != len(existing):
            self._daily_counts[player_uuid] = active
        return active

    def _prune_global(self, now: float) -> None:
        cutoff = now - SECONDS_PER_HOUR
        while self._global_hourly and self._global_hourly[0] <= cutoff:
            self._global_hourly.popleft()
