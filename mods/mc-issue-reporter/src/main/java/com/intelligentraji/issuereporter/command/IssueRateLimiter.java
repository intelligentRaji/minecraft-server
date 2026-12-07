package com.intelligentraji.issuereporter.command;

import java.util.ArrayDeque;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.function.LongSupplier;

/**
 * Thread-safe mod-side per-player rate limiter and in-flight guard enforced before calling mc-ai-sidecar.
 */
public final class IssueRateLimiter {
    static final long MILLIS_PER_SECOND = 1000L;
    static final long MILLIS_PER_DAY = 86_400_000L;

    private final LongSupplier clockMillis;
    private final Set<UUID> inFlight = new HashSet<>();
    private final Map<UUID, Long> lastRequestMillis = new HashMap<>();
    private final Map<UUID, Deque<Long>> dailyHistoryMillis = new HashMap<>();

    public record CheckResult(boolean allowed, String denialMessage, Integer retryAfterSeconds) {
        public static CheckResult permit() {
            return new CheckResult(true, null, null);
        }

        public static CheckResult deny(String message, Integer retryAfterSeconds) {
            return new CheckResult(false, message, retryAfterSeconds);
        }
    }

    public IssueRateLimiter() {
        this(System::currentTimeMillis);
    }

    public IssueRateLimiter(LongSupplier clockMillis) {
        this.clockMillis = clockMillis;
    }

    public synchronized CheckResult tryAcquire(
            UUID playerUuid, int cooldownSeconds, int dailyRequestLimit, boolean blockConcurrentRequests) {
        if (blockConcurrentRequests && inFlight.contains(playerUuid)) {
            return CheckResult.deny("Your previous report is still being processed. Please wait.", null);
        }

        long now = clockMillis.getAsLong();

        if (cooldownSeconds > 0) {
            Long last = lastRequestMillis.get(playerUuid);
            long cooldownMillis = cooldownSeconds * MILLIS_PER_SECOND;
            if (last != null) {
                long elapsed = now - last;
                if (elapsed < cooldownMillis) {
                    int retryAfter = toCeilingSeconds(cooldownMillis - elapsed);
                    return CheckResult.deny(
                            "Please wait " + retryAfter + "s before submitting another report.", retryAfter);
                }
            }
        }

        Deque<Long> history = pruneDailyHistory(playerUuid, now);
        if (dailyRequestLimit > 0 && history.size() >= dailyRequestLimit) {
            long oldest = history.peekFirst();
            int retryAfter = toCeilingSeconds((oldest + MILLIS_PER_DAY) - now);
            return CheckResult.deny("Daily /issue request limit (" + dailyRequestLimit + "/24h) reached.", retryAfter);
        }

        if (blockConcurrentRequests) {
            inFlight.add(playerUuid);
        }
        if (cooldownSeconds > 0) {
            lastRequestMillis.put(playerUuid, now);
        }
        if (dailyRequestLimit > 0) {
            history.addLast(now);
            dailyHistoryMillis.put(playerUuid, history);
        }

        return CheckResult.permit();
    }

    public synchronized void releaseInFlight(UUID playerUuid) {
        inFlight.remove(playerUuid);
    }

    private Deque<Long> pruneDailyHistory(UUID playerUuid, long now) {
        Deque<Long> history = dailyHistoryMillis.get(playerUuid);
        if (history == null) {
            return new ArrayDeque<>();
        }
        long cutoff = now - MILLIS_PER_DAY;
        while (!history.isEmpty() && history.peekFirst() <= cutoff) {
            history.pollFirst();
        }
        if (history.isEmpty()) {
            dailyHistoryMillis.remove(playerUuid);
        }
        return history;
    }

    private static int toCeilingSeconds(long remainingMillis) {
        if (remainingMillis <= 0L) {
            return 1;
        }
        long seconds = (remainingMillis + MILLIS_PER_SECOND - 1L) / MILLIS_PER_SECOND;
        return (int) Math.min(Integer.MAX_VALUE, Math.max(1L, seconds));
    }
}
