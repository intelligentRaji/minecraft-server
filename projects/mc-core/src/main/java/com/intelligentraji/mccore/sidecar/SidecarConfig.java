package com.intelligentraji.mccore.sidecar;

import java.time.Duration;
import java.util.Objects;
import java.util.function.Function;

/**
 * Immutable sidecar HTTP client settings sourced from environment variables with TOML fallbacks.
 * Shared secrets (AI_SIDECAR_TOKEN) are always read from the environment and never stored in TOML.
 */
public record SidecarConfig(
        String baseUrl,
        String token,
        Duration timeout
) {
    public static final String ENV_SIDECAR_URL = "AI_SIDECAR_URL";
    public static final String ENV_SIDECAR_TOKEN = "AI_SIDECAR_TOKEN";
    public static final String DEFAULT_BASE_URL = "http://mc-ai-sidecar:8000";
    public static final int DEFAULT_TIMEOUT_MS = 15_000;
    public static final int MIN_TIMEOUT_MS = 1_000;
    public static final int MAX_TIMEOUT_MS = 60_000;

    public SidecarConfig {
        baseUrl = normalizeBaseUrl(baseUrl);
        token = token == null ? "" : token.trim();
        Objects.requireNonNull(timeout, "timeout must not be null");
        if (timeout.isNegative() || timeout.isZero()) {
            throw new IllegalArgumentException("timeout must be positive, got: " + timeout);
        }
    }

    public static SidecarConfig fromEnvironment(String fallbackBaseUrl, int timeoutMs) {
        return fromEnvironment(System::getenv, fallbackBaseUrl, timeoutMs);
    }

    public static SidecarConfig fromEnvironment(
            Function<String, String> envReader,
            String fallbackBaseUrl,
            int timeoutMs
    ) {
        Objects.requireNonNull(envReader, "envReader must not be null");
        String envUrl = envReader.apply(ENV_SIDECAR_URL);
        String chosenUrl = (envUrl != null && !envUrl.isBlank()) ? envUrl : fallbackBaseUrl;
        String token = envReader.apply(ENV_SIDECAR_TOKEN);
        int clampedTimeoutMs = Math.max(MIN_TIMEOUT_MS, Math.min(MAX_TIMEOUT_MS, timeoutMs));
        return new SidecarConfig(chosenUrl, token, Duration.ofMillis(clampedTimeoutMs));
    }

    public boolean isTokenConfigured() {
        return !token.isEmpty();
    }

    public String resolveUrl(String path) {
        if (path == null || path.isBlank()) {
            return baseUrl;
        }
        String normalizedPath = path.startsWith("/") ? path : "/" + path;
        return baseUrl + normalizedPath;
    }

    public static String normalizeBaseUrl(String rawUrl) {
        String candidate = (rawUrl == null || rawUrl.isBlank()) ? DEFAULT_BASE_URL : rawUrl.trim();
        while (candidate.endsWith("/")) {
            candidate = candidate.substring(0, candidate.length() - 1);
        }
        return candidate.isEmpty() ? DEFAULT_BASE_URL : candidate;
    }
}
