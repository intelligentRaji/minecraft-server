"""Tests for TTLCache cooldowns, per-player daily quotas, and global hourly circuit breaker."""

from __future__ import annotations

from mc_ai_sidecar.rate_limit import SidecarRateLimiter


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_per_player_cooldown_blocks_then_expires() -> None:
    clock = FakeClock()
    limiter = SidecarRateLimiter(
        cooldown_seconds=60, daily_limit=5, global_hourly_limit=20, max_players=100, timer=clock
    )

    assert limiter.check_cooldown("player-1").allowed is True
    limiter.record_request("player-1")

    clock.advance(15)
    blocked = limiter.check_cooldown("player-1")
    assert blocked.allowed is False
    assert blocked.retry_after_seconds == 45
    assert limiter.check_cooldown("player-2").allowed is True

    clock.advance(46)
    assert limiter.check_cooldown("player-1").allowed is True


def test_duplicate_requests_do_not_consume_daily_create_quota() -> None:
    clock = FakeClock()
    limiter = SidecarRateLimiter(
        cooldown_seconds=10, daily_limit=2, global_hourly_limit=20, max_players=100, timer=clock
    )

    for _ in range(5):
        assert limiter.check_cooldown("player-1").allowed is True
        limiter.record_request("player-1")
        clock.advance(11)

    assert limiter.check_create_quota("player-1").allowed is True


def test_daily_player_quota_enforced_and_resets_after_24h() -> None:
    clock = FakeClock()
    limiter = SidecarRateLimiter(
        cooldown_seconds=0, daily_limit=2, global_hourly_limit=20, max_players=100, timer=clock
    )

    limiter.record_created("player-1")
    limiter.record_created("player-1")

    blocked = limiter.check_create_quota("player-1")
    assert blocked.allowed is False
    assert blocked.reason is not None
    assert "2/24h" in blocked.reason
    assert limiter.check_create_quota("player-2").allowed is True

    clock.advance(86401)
    assert limiter.check_create_quota("player-1").allowed is True


def test_global_hourly_circuit_breaker_blocks_all_players() -> None:
    clock = FakeClock()
    limiter = SidecarRateLimiter(
        cooldown_seconds=0, daily_limit=10, global_hourly_limit=2, max_players=100, timer=clock
    )

    limiter.record_created("player-1")
    limiter.record_created("player-2")

    blocked = limiter.check_create_quota("player-3")
    assert blocked.allowed is False
    assert blocked.retry_after_seconds is not None
    assert blocked.retry_after_seconds > 0

    clock.advance(3601)
    assert limiter.check_create_quota("player-3").allowed is True
