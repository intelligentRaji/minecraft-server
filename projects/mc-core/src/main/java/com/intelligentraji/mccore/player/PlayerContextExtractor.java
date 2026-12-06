package com.intelligentraji.mccore.player;

import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.item.ItemStack;
import net.minecraftforge.registries.ForgeRegistries;
import net.minecraftforge.versions.forge.ForgeVersion;

/**
 * Captures a lightweight (< 1 ms) live snapshot from a Forge ServerPlayer without NBT secrets.
 */
public final class PlayerContextExtractor {
    public static final String UNKNOWN_VALUE = "unknown";
    public static final String EMPTY_HAND_ITEM = "minecraft:air";

    private PlayerContextExtractor() {
    }

    public static PlayerSnapshot extract(ServerPlayer player, boolean includeCoordinates) {
        BlockPos pos = player.blockPosition();
        String dimension = sanitizeField(player.level().dimension().location().toString(), UNKNOWN_VALUE);
        String biome = player.level()
                .getBiome(pos)
                .unwrapKey()
                .map(key -> key.location().toString())
                .map(value -> sanitizeField(value, UNKNOWN_VALUE))
                .orElse(UNKNOWN_VALUE);

        String heldItem = extractHeldItemId(player.getMainHandItem());
        float health = sanitizeHealth(player.getHealth());
        String gameMode = sanitizeField(player.gameMode.getGameModeForPlayer().getName(), UNKNOWN_VALUE);
        PlayerCoordinates coordinates = includeCoordinates
                ? new PlayerCoordinates(pos.getX(), pos.getY(), pos.getZ())
                : null;
        String serverVersion = formatServerVersion(
                SharedConstants.getCurrentVersion().getName(),
                ForgeVersion.getVersion()
        );

        PlayerContext context = new PlayerContext(
                dimension,
                biome,
                heldItem,
                health,
                gameMode,
                coordinates,
                serverVersion
        );
        return new PlayerSnapshot(
                player.getUUID().toString(),
                sanitizeField(player.getGameProfile().getName(), UNKNOWN_VALUE),
                context
        );
    }

    public static String extractHeldItemId(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return EMPTY_HAND_ITEM;
        }
        ResourceLocation key = ForgeRegistries.ITEMS.getKey(stack.getItem());
        return key == null ? UNKNOWN_VALUE : sanitizeField(key.toString(), UNKNOWN_VALUE);
    }

    public static float sanitizeHealth(float rawHealth) {
        if (!Float.isFinite(rawHealth) || rawHealth < 0.0f) {
            return 0.0f;
        }
        return rawHealth;
    }

    public static String formatServerVersion(String minecraftVersion, String forgeVersion) {
        String mc = sanitizeField(minecraftVersion, "1.20.1");
        String forge = forgeVersion == null ? "" : forgeVersion.trim();
        if (forge.isEmpty()) {
            return "Forge " + mc;
        }
        return "Forge " + mc + " (" + forge + ")";
    }

    public static String sanitizeField(String raw, String fallback) {
        if (raw == null) {
            return fallback;
        }
        String trimmed = raw.trim();
        return trimmed.isEmpty() ? fallback : trimmed;
    }
}
