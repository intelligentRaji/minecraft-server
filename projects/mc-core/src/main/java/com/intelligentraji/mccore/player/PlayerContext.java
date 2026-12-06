package com.intelligentraji.mccore.player;

import com.google.gson.annotations.SerializedName;

/**
 * Lightweight ServerPlayer context snapshot matching mc-ai-sidecar's PlayerContext schema.
 */
public record PlayerContext(
        @SerializedName("dimension") String dimension,
        @SerializedName("biome") String biome,
        @SerializedName("held_item") String heldItem,
        @SerializedName("health") float health,
        @SerializedName("game_mode") String gameMode,
        @SerializedName("coordinates") PlayerCoordinates coordinates,
        @SerializedName("server_version") String serverVersion
) {
}
