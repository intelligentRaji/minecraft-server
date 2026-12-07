"""Direct unit tests for SQLite-backed cooldowns, pre-AI request quotas, and GitHub creation caps."""

from __future__ import annotations

import pytest

from mc_ai_sidecar.db import SidecarDatabase
from mc_ai_sidecar.rate_limit import EVENT_REQUEST, SidecarRateLimiter
from tests.fakes import FakeClock


def _make_limiter(
    db: SidecarDatabase,
    clock: FakeClock,
    *,
    cooldown_seconds: int = 60,
    daily_limit: int = 5,
    global_hourly_limit: int = 20,
    daily_request_limit: int = 10,
    global_hourly_request_limit: int = 30,
    global_daily_request_limit: int = 100,
) -> SidecarRateLimiter:
    return SidecarRateLimiter(
        db=db,
        cooldown_seconds=cooldown_seconds,
        daily_limit=daily_limit,
        global_hourly_limit=global_hourly_limit,
        daily_request_limit=daily_request_limit,
        global_hourly_request_limit=global_hourly_request_limit,
        global_daily_request_limit=global_daily_request_limit,
        timer=clock,
    )


def test_cooldown_allows_first_request(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock()
    limiter = _make_limiter(initialized_db, clock, cooldown_seconds=60)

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
def test_cooldown_blocks_within_window_with_ceil_retry_after(
    initialized_db: SidecarDatabase,
    elapsed: float,
    expected_retry: int,
) -> None:
    clock = FakeClock()
    limiter = _make_limiter(initialized_db, clock, cooldown_seconds=60)
    limiter.record_request("player-1")
    clock.advance(elapsed)

    result = limiter.check_cooldown("player-1")

    assert result.allowed is False, f"at t={clock.now} (elapsed={elapsed}s): expected blocked, got {result}"
    assert result.retry_after_seconds == expected_retry, (
        f"at t={clock.now} (elapsed={elapsed}s): expected retry_after={expected_retry}, got {result}"
    )


def test_cooldown_is_isolated_per_player(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock()
    limiter = _make_limiter(initialized_db, clock, cooldown_seconds=60)
    limiter.record_request("player-1")

    result = limiter.check_cooldown("player-2")

    assert result.allowed is True, f"at t={clock.now}: player-1 cooldown should not block player-2, got {result}"


def test_cooldown_expires_at_exact_boundary(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock()
    limiter = _make_limiter(initialized_db, clock, cooldown_seconds=60)
    limiter.record_request("player-1")
    clock.advance(60.0)

    result = limiter.check_cooldown("player-1")

    assert result.allowed is True, f"at t={clock.now}: expected cooldown expired at exact 60.0s boundary, got {result}"


def test_cooldown_zero_disables_cooldown_check_and_recording(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock()
    limiter = _make_limiter(initialized_db, clock, cooldown_seconds=0)
    limiter.record_request("player-1")

    result = limiter.check_cooldown("player-1")

    assert result.allowed is True, f"at t={clock.now}: expected cooldown_seconds=0 to always allow, got {result}"
    assert initialized_db.list_player_usage_timestamps("player-1", EVENT_REQUEST, after=0.0) == []


def test_duplicate_requests_do_not_consume_daily_create_quota(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock()
    limiter = _make_limiter(initialized_db, clock, cooldown_seconds=10, daily_limit=2)
    for _ in range(5):
        limiter.record_request("player-1")
        clock.advance(11.0)

    result = limiter.check_create_quota("player-1")

    assert result.allowed is True, f"at t={clock.now}: record_request must not consume creation quota, got {result}"


def test_daily_quota_blocks_player_at_limit_with_exact_retry_after(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock()
    limiter = _make_limiter(initialized_db, clock, cooldown_seconds=0, daily_limit=2)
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


def test_daily_quota_is_isolated_per_player(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock()
    limiter = _make_limiter(initialized_db, clock, cooldown_seconds=0, daily_limit=1)
    limiter.record_created("player-1")

    result = limiter.check_create_quota("player-2")

    assert result.allowed is True, f"at t={clock.now}: player-1 daily cap should not block player-2, got {result}"


def test_daily_quota_expires_staggered_timestamps(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock()
    limiter = _make_limiter(initialized_db, clock, cooldown_seconds=0, daily_limit=2)
    limiter.record_created("player-1")
    clock.advance(50000.0)
    limiter.record_created("player-1")
    clock.advance(36400.0)

    result = limiter.check_create_quota("player-1")

    assert result.allowed is True, (
        f"at t={clock.now}: oldest daily timestamp should have expired leaving 1/2 used, got {result}"
    )


def test_daily_quota_resets_at_exact_24h_boundary(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock()
    limiter = _make_limiter(initialized_db, clock, cooldown_seconds=0, daily_limit=1)
    limiter.record_created("player-1")
    clock.advance(86400.0)

    result = limiter.check_create_quota("player-1")

    assert result.allowed is True, f"at t={clock.now}: expected daily cap reset at exact 86400.0s, got {result}"


def test_global_hourly_limit_blocks_all_players_with_exact_retry_after(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock()
    limiter = _make_limiter(initialized_db, clock, cooldown_seconds=0, daily_limit=10, global_hourly_limit=2)
    limiter.record_created("player-1")
    clock.advance(120.0)
    limiter.record_created("player-2")
    clock.advance(0.1)

    result = limiter.check_create_quota("player-3")

    assert result.allowed is False, f"at t={clock.now}: expected global hourly cap to block player-3, got {result}"
    assert result.retry_after_seconds == 3480, (
        f"at t={clock.now}: expected retry_after=3480 from oldest global timestamp, got {result}"
    )


def test_global_hourly_limit_expires_staggered_timestamps(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock()
    limiter = _make_limiter(initialized_db, clock, cooldown_seconds=0, daily_limit=10, global_hourly_limit=2)
    limiter.record_created("player-1")
    clock.advance(1800.0)
    limiter.record_created("player-2")
    clock.advance(1800.0)

    result = limiter.check_create_quota("player-3")

    assert result.allowed is True, (
        f"at t={clock.now}: oldest global timestamp expired at 3600.0s leaving 1/2 used, got {result}"
    )


def test_global_hourly_limit_takes_precedence_over_daily_quota(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock()
    limiter = _make_limiter(initialized_db, clock, cooldown_seconds=0, daily_limit=1, global_hourly_limit=1)
    limiter.record_created("player-1")

    result = limiter.check_create_quota("player-1")

    assert result.allowed is False, f"at t={clock.now}: expected denial when both limits hit, got {result}"
    assert result.reason is not None, f"at t={clock.now}: expected denial reason, got {result}"
    assert "server-wide" in result.reason.lower(), (
        f"at t={clock.now}: expected global hourly limit reason to take precedence, got {result}"
    )


def test_ai_quota_blocks_player_at_daily_request_limit_with_exact_retry_after(
    initialized_db: SidecarDatabase,
) -> None:
    clock = FakeClock(1000.0)
    limiter = _make_limiter(
        initialized_db,
        clock,
        daily_request_limit=2,
        global_hourly_request_limit=10,
        global_daily_request_limit=20,
    )
    limiter.record_ai_request("player-1")
    clock.advance(60.0)
    limiter.record_ai_request("player-1")

    blocked = limiter.check_ai_quota("player-1")

    assert blocked.allowed is False
    assert blocked.retry_after_seconds == 86340


def test_ai_quota_daily_request_limit_is_isolated_per_player(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock(1000.0)
    limiter = _make_limiter(
        initialized_db,
        clock,
        daily_request_limit=1,
        global_hourly_request_limit=10,
        global_daily_request_limit=20,
    )
    limiter.record_ai_request("player-1")

    assert limiter.check_ai_quota("player-2").allowed is True


def test_ai_quota_daily_request_limit_resets_after_24h(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock(1000.0)
    limiter = _make_limiter(
        initialized_db,
        clock,
        daily_request_limit=1,
        global_hourly_request_limit=10,
        global_daily_request_limit=20,
    )
    limiter.record_ai_request("player-1")
    clock.advance(86400.0)

    assert limiter.check_ai_quota("player-1").allowed is True


def test_ai_quota_global_hourly_limit_blocks_all_players(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock(1000.0)
    limiter = _make_limiter(
        initialized_db,
        clock,
        daily_request_limit=10,
        global_hourly_request_limit=2,
        global_daily_request_limit=20,
    )
    limiter.record_ai_request("player-1")
    clock.advance(120.0)
    limiter.record_ai_request("player-2")

    blocked = limiter.check_ai_quota("player-3")

    assert blocked.allowed is False
    assert blocked.retry_after_seconds == 3480
    assert blocked.reason is not None
    assert "hourly" in blocked.reason.lower()


def test_ai_quota_global_hourly_limit_resets_after_one_hour(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock(1000.0)
    limiter = _make_limiter(
        initialized_db,
        clock,
        daily_request_limit=10,
        global_hourly_request_limit=1,
        global_daily_request_limit=20,
    )
    limiter.record_ai_request("player-1")
    clock.advance(3600.0)

    assert limiter.check_ai_quota("player-2").allowed is True


def test_ai_quota_global_daily_limit_blocks_all_players(initialized_db: SidecarDatabase) -> None:
    clock = FakeClock(1000.0)
    limiter = _make_limiter(
        initialized_db,
        clock,
        daily_request_limit=10,
        global_hourly_request_limit=10,
        global_daily_request_limit=2,
    )
    limiter.record_ai_request("player-1")
    clock.advance(3700.0)
    limiter.record_ai_request("player-2")

    blocked = limiter.check_ai_quota("player-3")

    assert blocked.allowed is False
    assert blocked.reason is not None
    assert "daily" in blocked.reason.lower()


@pytest.mark.parametrize(
    ("global_daily", "global_hourly", "player_daily", "expected_keyword"),
    [
        pytest.param(1, 1, 1, "daily", id="global-daily-beats-hourly-and-player"),
        pytest.param(5, 1, 1, "hourly", id="global-hourly-beats-player"),
    ],
)
def test_ai_quota_precedence_prefers_broader_global_cap(
    initialized_db: SidecarDatabase,
    global_daily: int,
    global_hourly: int,
    player_daily: int,
    expected_keyword: str,
) -> None:
    clock = FakeClock(1000.0)
    limiter = _make_limiter(
        initialized_db,
        clock,
        daily_request_limit=player_daily,
        global_hourly_request_limit=global_hourly,
        global_daily_request_limit=global_daily,
    )
    limiter.record_ai_request("player-1")

    blocked = limiter.check_ai_quota("player-1")

    assert blocked.allowed is False
    assert blocked.reason is not None
    assert "server-wide" in blocked.reason.lower()
    assert expected_keyword in blocked.reason.lower()


def test_rate_limiter_persists_cooldown_and_quotas_across_restarts(
    initialized_db: SidecarDatabase,
) -> None:
    clock = FakeClock(1000.0)
    first_instance = _make_limiter(
        initialized_db,
        clock,
        cooldown_seconds=60,
        daily_limit=1,
        daily_request_limit=1,
    )
    first_instance.record_request("player-1")
    first_instance.record_ai_request("player-1")
    first_instance.record_created("player-1")

    restarted = _make_limiter(
        initialized_db,
        clock,
        cooldown_seconds=60,
        daily_limit=1,
        daily_request_limit=1,
    )

    assert restarted.check_cooldown("player-1").allowed is False
    assert restarted.check_ai_quota("player-1").allowed is False
    assert restarted.check_create_quota("player-1").allowed is False


@pytest.mark.parametrize(
    ("cooldown_seconds", "advance_seconds", "expected_removed"),
    [
        pytest.param(60, 86401.0, 3, id="default-24h-retention-prunes-all"),
        pytest.param(100000, 90000.0, 0, id="cooldown-exceeding-24h-extends-retention"),
    ],
)
def test_rate_limiter_prune_expired_respects_retention_window(
    initialized_db: SidecarDatabase,
    cooldown_seconds: int,
    advance_seconds: float,
    expected_removed: int,
) -> None:
    clock = FakeClock(1000.0)
    limiter = _make_limiter(initialized_db, clock, cooldown_seconds=cooldown_seconds)
    limiter.record_request("player-1")
    limiter.record_ai_request("player-1")
    limiter.record_created("player-1")
    clock.advance(advance_seconds)

    removed = limiter.prune_expired()

    assert removed == expected_removed
