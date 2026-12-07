package com.intelligentraji.mccore.sidecar;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.Duration;
import java.util.HashMap;
import java.util.Map;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.MethodSource;
import org.junit.jupiter.params.provider.NullAndEmptySource;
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
    }

    @ParameterizedTest
    @MethodSource("partialConfigCases")
    void fromEnvironmentRequiresBothUrlAndTokenToBeConfigured(
            String envUrl, String envToken, boolean expectedUrl, boolean expectedToken) {
        Map<String, String> env = new HashMap<>();
        if (envUrl != null) {
            env.put(SidecarConfig.ENV_SIDECAR_URL, envUrl);
        }
        if (envToken != null) {
            env.put(SidecarConfig.ENV_SIDECAR_TOKEN, envToken);
        }

        SidecarConfig config = SidecarConfig.fromEnvironment(env::get, 15_000);

        assertEquals(expectedUrl, config.isUrlConfigured());
        assertEquals(expectedToken, config.isTokenConfigured());
        assertFalse(config.isConfigured());
    }

    private static Stream<Arguments> partialConfigCases() {
        return Stream.of(
                Arguments.of("http://mc-ai-sidecar:8000", null, true, false),
                Arguments.of(null, "secret-token", false, true));
    }

    @ParameterizedTest
    @CsvSource({"500, 1000", "15000, 15000", "120000, 60000"})
    void fromEnvironmentClampsTimeoutWithinSafeBounds(int rawTimeoutMs, int expectedTimeoutMs) {
        SidecarConfig config = SidecarConfig.fromEnvironment(key -> null, rawTimeoutMs);

        assertEquals(Duration.ofMillis(expectedTimeoutMs), config.timeout());
    }

    @ParameterizedTest
    @NullAndEmptySource
    @ValueSource(strings = {"   ", "///"})
    void normalizeBaseUrlReturnsEmptyStringForBlankOrSlashOnlyInputs(String rawUrl) {
        assertEquals("", SidecarConfig.normalizeBaseUrl(rawUrl));
    }

    @ParameterizedTest
    @MethodSource("resolveUrlCases")
    void resolveUrlJoinsPathWithoutDoubleSlashes(String path, String expectedUrl) {
        SidecarConfig config = new SidecarConfig("http://mc-ai-sidecar:8000/", "tok", Duration.ofSeconds(10));

        assertEquals(expectedUrl, config.resolveUrl(path));
    }

    private static Stream<Arguments> resolveUrlCases() {
        return Stream.of(
                Arguments.of("/api/v1/issues", "http://mc-ai-sidecar:8000/api/v1/issues"),
                Arguments.of("api/v1/issues", "http://mc-ai-sidecar:8000/api/v1/issues"),
                Arguments.of("", "http://mc-ai-sidecar:8000"),
                Arguments.of("   ", "http://mc-ai-sidecar:8000"),
                Arguments.of(null, "http://mc-ai-sidecar:8000"));
    }

    @Test
    void resolveUrlReturnsEmptyStringWhenBaseUrlBlank() {
        SidecarConfig config = new SidecarConfig("", "tok", Duration.ofSeconds(10));

        assertEquals("", config.resolveUrl("/api/v1/issues"));
    }

    @ParameterizedTest
    @ValueSource(longs = {0L, -5L})
    void constructorRejectsNonPositiveTimeout(long invalidSeconds) {
        assertThrows(
                IllegalArgumentException.class,
                () -> new SidecarConfig("http://mc-ai-sidecar:8000", "tok", Duration.ofSeconds(invalidSeconds)));
    }
}
