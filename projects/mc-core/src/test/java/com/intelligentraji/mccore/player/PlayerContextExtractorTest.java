package com.intelligentraji.mccore.player;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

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
    @CsvSource({
            "1.20.1, 47.4.28, Forge 1.20.1 (47.4.28)",
            "1.20.1, '', Forge 1.20.1"
    })
    void formatServerVersionFormatsMinecraftAndForgeVersions(String mc, String forge, String expected) {
        assertEquals(expected, PlayerContextExtractor.formatServerVersion(mc, forge));
    }

    @Test
    void sanitizeFieldFallsBackOnBlankValues() {
        assertEquals("unknown", PlayerContextExtractor.sanitizeField("   ", "unknown"));
        assertEquals("unknown", PlayerContextExtractor.sanitizeField(null, "unknown"));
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
                "Forge 1.20.1 (47.4.28)"
        );

        JsonObject json = JsonParser.parseString(gson.toJson(context)).getAsJsonObject();

        assertEquals("twilightforest:twilight_forest", json.get("dimension").getAsString());
        assertEquals("twilightforest:firefly_forest", json.get("biome").getAsString());
        assertEquals("waystones:warp_stone", json.get("held_item").getAsString());
        assertEquals(14.0f, json.get("health").getAsFloat());
        assertEquals("survival", json.get("game_mode").getAsString());
        assertTrue(json.get("coordinates").isJsonNull());
        assertEquals("Forge 1.20.1 (47.4.28)", json.get("server_version").getAsString());
    }
}
