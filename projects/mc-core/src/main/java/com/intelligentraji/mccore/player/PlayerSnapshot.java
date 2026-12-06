package com.intelligentraji.mccore.player;

/**
 * Player attribution paired with a lightweight live PlayerContext snapshot.
 */
public record PlayerSnapshot(
        String playerUuid,
        String playerName,
        PlayerContext context
) {
}
