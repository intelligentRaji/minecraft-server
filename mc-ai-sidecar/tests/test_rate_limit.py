"""Direct unit tests for TTLCache cooldowns, per-player daily quotas, and global hourly caps."""

from __future__ import annotations

import pytest

from mc_ai_sidecar.rate_limit import SidecarRateLimiter


class FakeClock:
    """Monotonic virtual clock for deterministic TTL and sliding-window tests."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError(f"Monotonic clock cannot move backwards by {seconds}s.")
        self.now += seconds


def _make_limiter(
    clock: FakeClock,
    *,
    cooldown_seconds: int = 60,
    daily_limit: int = 5,
    global_hourly_limit: int = 20,
    max_players: int = 100,
) -> SidecarRateLimiter:
    return SidecarRateLimiter(
        cooldown_seconds=cooldown_seconds,
        daily_limit=daily_limit,
        global_hourly_limit=global_hourly_limit,
        max_players=max_players,
        timer=clock,
    )


def test_cooldown_allows_first_request() -> None:
    clock = FakeClock()
    limiter = _make_limiter(clock, cooldown_seconds=60)

    result = limiter.check_cooldown("player-1")

    assert result.allowed is True, f"at t={clock.now}: expected first request allowed, got {result}"


@pytest.mark.parametrize(
    ("elapsed", "expected_retry"),
    [
        (15.0, 45),
        (15.2, 45),
        (59.9, 1),
    ],
)
def test_cooldown_blocks_within_window_with_ceil_retry_after(elapsed: float, expected_retry: int) -> None:
    clock = FakeClock()
    limiter = _make_limiter(clock, cooldown_seconds=60)
    limiter.record_request("player-1")
    clock.advance(elapsed)

    result = limiter.check_cooldown("player-1")

    assert result.allowed is False, f"at t={clock.now} (elapsed={elapsed}s): expected blocked, got {result}"
    assert result.retry_after_seconds == expected_retry, (
        f"at t={clock.now} (elapsed={elapsed}s): expected retry_after={expected_retry}, got {result}"
    )


def test_cooldown_is_isolated_per_player() -> None:
    clock = FakeClock()
    limiter = _make_limiter(clock, cooldown_seconds=60)
    limiter.record_request("player-1")

    result = limiter.check_cooldown("player-2")

    assert result.allowed is True, f"at t={clock.now}: player-1 cooldown should not block player-2, got {result}"


def test_cooldown_expires_at_exact_boundary() -> None:
    clock = FakeClock()
    limiter = _make_limiter(clock, cooldown_seconds=60)
    limiter.record_request("player-1")
    clock.advance(60.0)

    result = limiter.check_cooldown("player-1")

    assert result.allowed is True, f"at t={clock.now}: expected cooldown expired at exact 60.0s boundary, got {result}"


def test_cooldown_zero_disables_cooldown_check_and_recording() -> None:
    clock = FakeClock()
    limiter = _make_limiter(clock, cooldown_seconds=0)
    limiter.record_request("player-1")

    result = limiter.check_cooldown("player-1")

    assert result.allowed is True, f"at t={clock.now}: expected cooldown_seconds=0 to always allow, got {result}"


def test_duplicate_requests_do_not_consume_daily_create_quota() -> None:
    clock = FakeClock()
    limiter = _make_limiter(clock, cooldown_seconds=10, daily_limit=2)
    for _ in range(5):
        limiter.record_request("player-1")
        clock.advance(11.0)

    result = limiter.check_create_quota("player-1")

    assert result.allowed is True, f"at t={clock.now}: record_request must not consume creation quota, got {result}"


def test_daily_quota_blocks_player_at_limit_with_exact_retry_after() -> None:
    clock = FakeClock()
    limiter = _make_limiter(clock, cooldown_seconds=0, daily_limit=2)
    limiter.record_created("player-1")
    clock.advance(100.0)
    limiter.record_created("player-1")
    clock.advance(0.2)

    result = limiter.check_create_quota("player-1")

    assert result.allowed is False, f"at t={clock.now}: expected daily quota denial, got {result}"
    assert result.reason is not None, f"at t={clock.now}: expected denial reason, got {result}"
    assert "2/24h" in result.reason, f"Expected daily limit in reason, got {result.reason!r}"
    assert result.retry_after_seconds == 86300, (
        f"at t={clock.now}: expected retry_after=86300 from oldest timestamp, got {result}"
    )


def test_daily_quota_is_isolated_per_player() -> None:
    clock = FakeClock()
    limiter = _make_limiter(clock, cooldown_seconds=0, daily_limit=1)
    limiter.record_created("player-1")

    result = limiter.check_create_quota("player-2")

    assert result.allowed is True, f"at t={clock.now}: player-1 daily cap should not block player-2, got {result}"


def test_daily_quota_prunes_staggered_expired_timestamps() -> None:
    clock = FakeClock()
    limiter = _make_limiter(clock, cooldown_seconds=0, daily_limit=2)
    limiter.record_created("player-1")
    clock.advance(50000.0)
    limiter.record_created("player-1")
    # Advance so the first timestamp is > 24h old while the second is still within 24h (TTL refreshed at t=51000).
    clock.advance(36400.0)

    result = limiter.check_create_quota("player-1")

    assert result.allowed is True, (
        f"at t={clock.now}: oldest daily timestamp should have pruned leaving 1/2 used, got {result}"
    )


def test_daily_quota_resets_at_exact_24h_boundary() -> None:
    clock = FakeClock()
    limiter = _make_limiter(clock, cooldown_seconds=0, daily_limit=1)
    limiter.record_created("player-1")
    clock.advance(86400.0)

    result = limiter.check_create_quota("player-1")

    assert result.allowed is True, f"at t={clock.now}: expected daily cap reset at exact 86400.0s, got {result}"


def test_daily_quota_evicts_player_key_when_all_timestamps_expire() -> None:
    clock = FakeClock()
    limiter = _make_limiter(clock, cooldown_seconds=0, daily_limit=2)
    limiter.record_created("player-1")
    clock.advance(1000.0)
    limiter.record_created("player-1")
    # Trigger a partial prune at t=1000+86400 so TTLCache entry TTL is refreshed to t+86400.
    clock.advance(85400.0)
    limiter.check_create_quota("player-1")
    # Advance past the second timestamp while TTLCache entry itself would still be alive unless popped.
    clock.advance(1000.0)

    result = limiter.check_create_quota("player-1")

    assert result.allowed is True, f"at t={clock.now}: expected full expiry to allow player-1, got {result}"
    assert "player-1" not in limiter._daily_counts, (
        f"at t={clock.now}: expected fully expired player-1 key to be popped from _daily_counts"
    )


def test_global_hourly_limit_blocks_all_players_with_exact_retry_after() -> None:
    clock = FakeClock()
    limiter = _make_limiter(clock, cooldown_seconds=0, daily_limit=10, global_hourly_limit=2)
    limiter.record_created("player-1")
    clock.advance(120.0)
    limiter.record_created("player-2")
    clock.advance(0.1)

    result = limiter.check_create_quota("player-3")

    assert result.allowed is False, f"at t={clock.now}: expected global hourly cap to block player-3, got {result}"
    assert result.retry_after_seconds == 3480, (
        f"at t={clock.now}: expected retry_after=3480 from oldest global timestamp, got {result}"
    )


def test_global_hourly_limit_prunes_staggered_expired_timestamps() -> None:
    clock = FakeClock()
    limiter = _make_limiter(clock, cooldown_seconds=0, daily_limit=10, global_hourly_limit=2)
    limiter.record_created("player-1")
    clock.advance(1800.0)
    limiter.record_created("player-2")
    clock.advance(1800.0)

    result = limiter.check_create_quota("player-3")

    assert result.allowed is True, (
        f"at t={clock.now}: oldest global timestamp expired at 3600.0s leaving 1/2 used, got {result}"
    )


def test_global_hourly_limit_takes_precedence_over_daily_quota() -> None:
    clock = FakeClock()
    limiter = _make_limiter(clock, cooldown_seconds=0, daily_limit=1, global_hourly_limit=1)
    limiter.record_created("player-1")

    result = limiter.check_create_quota("player-1")

    assert result.allowed is False, f"at t={clock.now}: expected denial when both limits hit, got {result}"
    assert result.reason is not None, f"at t={clock.now}: expected denial reason, got {result}"
    assert "server-wide" in result.reason.lower(), (
        f"at t={clock.now}: expected global hourly limit reason to take precedence, got {result}"
    )


def test_max_players_bounds_cooldown_cache_capacity() -> None:
    clock = FakeClock()
    limiter = _make_limiter(clock, cooldown_seconds=60, max_players=2)
    limiter.record_request("player-1")
    limiter.record_request("player-2")
    limiter.record_request("player-3")

    assert len(limiter._cooldowns) == 2, f"Expected _cooldowns bounded to max_players=2, got {len(limiter._cooldowns)}"
