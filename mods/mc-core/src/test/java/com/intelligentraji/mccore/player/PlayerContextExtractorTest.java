package com.intelligentraji.mccore.player;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.util.Set;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import org.junit.jupiter.params.provider.NullAndEmptySource;
import org.junit.jupiter.params.provider.ValueSource;

class PlayerContextExtractorTest {
    @ParameterizedTest
    @ValueSource(floats = {Float.NaN, Float.POSITIVE_INFINITY, Float.NEGATIVE_INFINITY, -1.5f})
    void sanitizeHealthClampsNonFiniteAndNegativeValuesToZero(float rawHealth) {
        assertEquals(0.0f, PlayerContextExtractor.sanitizeHealth(rawHealth));
    }

    @Test
    void sanitizeHealthPreservesValidPositiveValue() {
        assertEquals(14.5f, PlayerContextExtractor.sanitizeHealth(14.5f));
    }

    @ParameterizedTest
    @MethodSource("serverVersionCases")
    void formatServerVersionFormatsMinecraftAndForgeVersions(String mc, String forge, String expected) {
        assertEquals(expected, PlayerContextExtractor.formatServerVersion(mc, forge));
    }

    private static Stream<Arguments> serverVersionCases() {
        return Stream.of(
                Arguments.of("1.20.1", "47.4.28", "Forge 1.20.1 (47.4.28)"),
                Arguments.of("1.20.1", "", "Forge 1.20.1"),
                Arguments.of(null, null, "Forge 1.20.1"),
                Arguments.of("  1.20.1  ", "  47.4.28  ", "Forge 1.20.1 (47.4.28)"));
    }

    @ParameterizedTest
    @NullAndEmptySource
    @ValueSource(strings = {"   "})
    void sanitizeFieldFallsBackWhenNullOrBlank(String rawValue) {
        assertEquals("unknown", PlayerContextExtractor.sanitizeField(rawValue, "unknown"));
    }

    @Test
    void sanitizeFieldTrimsNonBlankValue() {
        assertEquals("survival", PlayerContextExtractor.sanitizeField("  survival  ", "unknown"));
    }

    @Test
    void playerContextSerializesWithExactSidecarSnakeCaseKeys() {
        Gson gson = new GsonBuilder().serializeNulls().create();
        PlayerContext context = new PlayerContext(
                "twilightforest:twilight_forest",
                "twilightforest:firefly_forest",
                "waystones:warp_stone",
                14.0f,
                "survival",
                null,
                "Forge 1.20.1 (47.4.28)");

        JsonObject json = JsonParser.parseString(gson.toJson(context)).getAsJsonObject();

        assertEquals(
                Set.of("dimension", "biome", "held_item", "health", "game_mode", "coordinates", "server_version"),
                json.keySet());
        assertEquals("twilightforest:twilight_forest", json.get("dimension").getAsString());
        assertEquals("twilightforest:firefly_forest", json.get("biome").getAsString());
        assertEquals("waystones:warp_stone", json.get("held_item").getAsString());
        assertEquals(14.0f, json.get("health").getAsFloat());
        assertEquals("survival", json.get("game_mode").getAsString());
        assertTrue(json.has("coordinates"), "Expected explicit coordinates key in serialized JSON");
        assertTrue(json.get("coordinates").isJsonNull());
        assertEquals("Forge 1.20.1 (47.4.28)", json.get("server_version").getAsString());
    }
}
