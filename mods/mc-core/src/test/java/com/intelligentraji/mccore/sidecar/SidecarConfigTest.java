package com.intelligentraji.mccore.sidecar;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.Duration;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;

class SidecarConfigTest {
    @Test
    void fromEnvironmentReadsUrlAndTokenFromEnv() {
        Map<String, String> env = Map.of(
                SidecarConfig.ENV_SIDECAR_URL, "http://custom-sidecar:9000///",
                SidecarConfig.ENV_SIDECAR_TOKEN, "  secret-token  ");

        SidecarConfig config = SidecarConfig.fromEnvironment(env::get, 12_000);

        assertEquals("http://custom-sidecar:9000", config.baseUrl());
        assertEquals("secret-token", config.token());
        assertEquals(Duration.ofMillis(12_000), config.timeout());
        assertTrue(config.isUrlConfigured());
        assertTrue(config.isTokenConfigured());
        assertTrue(config.isConfigured());
    }

    @Test
    void fromEnvironmentMarksConfigIncompleteWhenEnvMissing() {
        Map<String, String> env = Map.of();

        SidecarConfig config = SidecarConfig.fromEnvironment(env::get, 15_000);

        assertEquals("", config.baseUrl());
        assertEquals("", config.token());
        assertFalse(config.isUrlConfigured());
        assertFalse(config.isTokenConfigured());
        assertFalse(config.isConfigured());
        assertEquals("", config.resolveUrl("/api/v1/issues"));
    }

    @ParameterizedTest
    @CsvSource({"500, 1000", "15000, 15000", "120000, 60000"})
    void fromEnvironmentClampsTimeoutWithinSafeBounds(int rawTimeoutMs, int expectedTimeoutMs) {
        SidecarConfig config = SidecarConfig.fromEnvironment(key -> null, rawTimeoutMs);

        assertEquals(Duration.ofMillis(expectedTimeoutMs), config.timeout());
    }

    @ParameterizedTest
    @CsvSource({
        "/api/v1/issues, http://mc-ai-sidecar:8000/api/v1/issues",
        "api/v1/issues, http://mc-ai-sidecar:8000/api/v1/issues",
        "'', http://mc-ai-sidecar:8000"
    })
    void resolveUrlJoinsPathWithoutDoubleSlashes(String path, String expectedUrl) {
        SidecarConfig config = new SidecarConfig("http://mc-ai-sidecar:8000/", "tok", Duration.ofSeconds(10));

        assertEquals(expectedUrl, config.resolveUrl(path));
    }

    @ParameterizedTest
    @ValueSource(longs = {0L, -5L})
    void constructorRejectsNonPositiveTimeout(long invalidSeconds) {
        assertThrows(
                IllegalArgumentException.class,
                () -> new SidecarConfig("http://mc-ai-sidecar:8000", "tok", Duration.ofSeconds(invalidSeconds)));
    }
}
