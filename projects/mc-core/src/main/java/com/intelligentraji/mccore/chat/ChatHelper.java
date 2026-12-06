package com.intelligentraji.mccore.chat;

import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.ClickEvent;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.HoverEvent;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.network.chat.Style;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;

import java.util.List;
import java.util.Locale;
import java.util.UUID;

/**
 * Shared Minecraft Tellraw component helpers and thread-safe private message delivery.
 */
public final class ChatHelper {
    private ChatHelper() {
    }

    public static MutableComponent prefix(String label, ChatFormatting color) {
        return Component.literal("[" + label + "] ").withStyle(color);
    }

    public static MutableComponent clickableLink(String label, String url, String hoverText) {
        MutableComponent component = Component.literal(label);
        if (!isSafeHttpUrl(url)) {
            return component.withStyle(ChatFormatting.AQUA);
        }
        Style style = Style.EMPTY
                .withColor(ChatFormatting.AQUA)
                .withUnderlined(true)
                .withClickEvent(new ClickEvent(ClickEvent.Action.OPEN_URL, url.trim()));
        if (hoverText != null && !hoverText.isBlank()) {
            style = style.withHoverEvent(new HoverEvent(
                    HoverEvent.Action.SHOW_TEXT,
                    Component.literal(hoverText).withStyle(ChatFormatting.GRAY)
            ));
        }
        return component.withStyle(style);
    }

    public static boolean isSafeHttpUrl(String url) {
        if (url == null) {
            return false;
        }
        String normalized = url.trim().toLowerCase(Locale.ROOT);
        return normalized.startsWith("https://") || normalized.startsWith("http://");
    }

    public static void sendImmediate(ServerPlayer player, Component message) {
        if (player == null || message == null) {
            return;
        }
        player.sendSystemMessage(message);
    }

    public static void sendImmediateLines(ServerPlayer player, List<Component> lines) {
        if (player == null || lines == null || lines.isEmpty()) {
            return;
        }
        for (Component line : lines) {
            if (line != null) {
                player.sendSystemMessage(line);
            }
        }
    }

    /**
     * Safely marshals private message delivery onto the Minecraft main server thread.
     * Drops silently if the player disconnected while an async sidecar request was in flight.
     */
    public static void sendPrivate(MinecraftServer server, UUID playerUuid, Component message) {
        if (server == null || playerUuid == null || message == null) {
            return;
        }
        sendPrivateLines(server, playerUuid, List.of(message));
    }

    /**
     * Safely marshals multi-line private chat output onto the Minecraft main server thread.
     */
    public static void sendPrivateLines(MinecraftServer server, UUID playerUuid, List<Component> lines) {
        if (server == null || playerUuid == null || lines == null || lines.isEmpty()) {
            return;
        }
        List<Component> snapshot = List.copyOf(lines);
        server.execute(() -> {
            ServerPlayer player = server.getPlayerList().getPlayer(playerUuid);
            if (player != null) {
                sendImmediateLines(player, snapshot);
            }
        });
    }
}
