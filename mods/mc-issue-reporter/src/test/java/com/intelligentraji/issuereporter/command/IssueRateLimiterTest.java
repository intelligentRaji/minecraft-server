package com.intelligentraji.issuereporter.command;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.UUID;
import java.util.concurrent.atomic.AtomicLong;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class IssueRateLimiterTest {
    private static final UUID PLAYER_ONE = UUID.fromString("00000000-0000-0000-0000-000000000001");
    private static final UUID PLAYER_TWO = UUID.fromString("00000000-0000-0000-0000-000000000002");

    private AtomicLong clockMillis;
    private IssueRateLimiter limiter;

    @BeforeEach
    void setUp() {
        clockMillis = new AtomicLong(1_000_000L);
        limiter = new IssueRateLimiter(clockMillis::get);
    }

    @Test
    void tryAcquirePermitsFirstRequest() {
        IssueRateLimiter.CheckResult result = limiter.tryAcquire(PLAYER_ONE, 60, 10, true);

        assertTrue(result.allowed());
        assertNull(result.denialMessage());
        assertNull(result.retryAfterSeconds());
    }

    @Test
    void tryAcquireBlocksConcurrentRequestForSamePlayer() {
        limiter.tryAcquire(PLAYER_ONE, 0, 10, true);

        IssueRateLimiter.CheckResult blocked = limiter.tryAcquire(PLAYER_ONE, 0, 10, true);

        assertFalse(blocked.allowed());
        assertEquals("Your previous report is still being processed. Please wait.", blocked.denialMessage());
        assertNull(blocked.retryAfterSeconds());
    }

    @Test
    void tryAcquireInFlightLockIsIsolatedPerPlayer() {
        limiter.tryAcquire(PLAYER_ONE, 0, 10, true);

        IssueRateLimiter.CheckResult otherPlayer = limiter.tryAcquire(PLAYER_TWO, 0, 10, true);

        assertTrue(otherPlayer.allowed());
    }

    @Test
    void tryAcquirePermitsRequestAfterReleaseInFlight() {
        limiter.tryAcquire(PLAYER_ONE, 0, 10, true);
        limiter.releaseInFlight(PLAYER_ONE);

        IssueRateLimiter.CheckResult next = limiter.tryAcquire(PLAYER_ONE, 0, 10, true);

        assertTrue(next.allowed());
    }

    @ParameterizedTest
    @CsvSource({"15000, 45", "15200, 45", "59999, 1"})
    void tryAcquireBlocksWithinCooldownWindowWithCeilingRetryAfter(long elapsedMillis, int expectedRetrySeconds) {
        limiter.tryAcquire(PLAYER_ONE, 60, 10, false);
        clockMillis.addAndGet(elapsedMillis);

        IssueRateLimiter.CheckResult blocked = limiter.tryAcquire(PLAYER_ONE, 60, 10, false);

        assertFalse(blocked.allowed());
        assertEquals(expectedRetrySeconds, blocked.retryAfterSeconds());
        assertEquals(
                "Please wait " + expectedRetrySeconds + "s before submitting another report.", blocked.denialMessage());
    }

    @Test
    void tryAcquirePermitsRequestAfterCooldownExpires() {
        limiter.tryAcquire(PLAYER_ONE, 60, 10, false);
        clockMillis.addAndGet(60_000L);

        IssueRateLimiter.CheckResult result = limiter.tryAcquire(PLAYER_ONE, 60, 10, false);

        assertTrue(result.allowed());
    }

    @Test
    void tryAcquireCooldownIsIsolatedPerPlayer() {
        limiter.tryAcquire(PLAYER_ONE, 60, 10, false);

        IssueRateLimiter.CheckResult otherPlayer = limiter.tryAcquire(PLAYER_TWO, 60, 10, false);

        assertTrue(otherPlayer.allowed());
    }

    @Test
    void tryAcquireBlocksPlayerAtDailyRequestLimit() {
        limiter.tryAcquire(PLAYER_ONE, 0, 2, false);
        clockMillis.addAndGet(60_000L);
        limiter.tryAcquire(PLAYER_ONE, 0, 2, false);

        IssueRateLimiter.CheckResult blocked = limiter.tryAcquire(PLAYER_ONE, 0, 2, false);

        assertFalse(blocked.allowed());
        assertEquals(86_340, blocked.retryAfterSeconds());
        assertEquals("Daily /issue request limit (2/24h) reached.", blocked.denialMessage());
    }

    @Test
    void tryAcquireDailyRequestLimitIsIsolatedPerPlayer() {
        limiter.tryAcquire(PLAYER_ONE, 0, 1, false);

        IssueRateLimiter.CheckResult otherPlayer = limiter.tryAcquire(PLAYER_TWO, 0, 1, false);

        assertTrue(otherPlayer.allowed());
    }

    @Test
    void tryAcquireRetainsNewerEntryAfterStaggeredDailyExpiry() {
        limiter.tryAcquire(PLAYER_ONE, 0, 2, false);
        clockMillis.addAndGet(60_000L);
        limiter.tryAcquire(PLAYER_ONE, 0, 2, false);
        clockMillis.addAndGet(86_340_000L);
        limiter.tryAcquire(PLAYER_ONE, 0, 2, false);

        IssueRateLimiter.CheckResult fourth = limiter.tryAcquire(PLAYER_ONE, 0, 2, false);

        assertFalse(fourth.allowed());
        assertEquals(60, fourth.retryAfterSeconds());
    }

    @Test
    void tryAcquirePermitsRequestAfterFullDailyHistoryExpiry() {
        limiter.tryAcquire(PLAYER_ONE, 0, 1, false);
        clockMillis.addAndGet(86_400_001L);

        IssueRateLimiter.CheckResult result = limiter.tryAcquire(PLAYER_ONE, 0, 1, false);

        assertTrue(result.allowed());
    }

    @Test
    void tryAcquireCooldownDenialDoesNotLeakInFlightState() {
        limiter.tryAcquire(PLAYER_ONE, 60, 10, true);
        limiter.releaseInFlight(PLAYER_ONE);
        limiter.tryAcquire(PLAYER_ONE, 60, 10, true);
        clockMillis.addAndGet(60_000L);

        IssueRateLimiter.CheckResult afterCooldown = limiter.tryAcquire(PLAYER_ONE, 60, 10, true);

        assertTrue(afterCooldown.allowed());
    }

    @Test
    void tryAcquireDailyLimitDenialDoesNotLeakInFlightState() {
        limiter.tryAcquire(PLAYER_ONE, 0, 1, true);
        limiter.releaseInFlight(PLAYER_ONE);
        limiter.tryAcquire(PLAYER_ONE, 0, 1, true);
        clockMillis.addAndGet(86_400_000L);

        IssueRateLimiter.CheckResult afterReset = limiter.tryAcquire(PLAYER_ONE, 0, 1, true);

        assertTrue(afterReset.allowed());
    }

    @Test
    void tryAcquireDisablesChecksWhenLimitsAreZeroOrConcurrencyDisabled() {
        assertTrue(limiter.tryAcquire(PLAYER_ONE, 0, 0, false).allowed());
        assertTrue(limiter.tryAcquire(PLAYER_ONE, 0, 0, false).allowed());
        assertTrue(limiter.tryAcquire(PLAYER_ONE, 0, 0, false).allowed());
    }
}
