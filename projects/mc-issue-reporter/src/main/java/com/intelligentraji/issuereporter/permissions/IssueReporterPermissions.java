package com.intelligentraji.issuereporter.permissions;

import net.minecraft.server.level.ServerPlayer;
import net.minecraftforge.eventbus.api.SubscribeEvent;
import net.minecraftforge.server.permission.PermissionAPI;
import net.minecraftforge.server.permission.events.PermissionGatherEvent;
import net.minecraftforge.server.permission.nodes.PermissionNode;
import net.minecraftforge.server.permission.nodes.PermissionTypes;

/**
 * Forge PermissionAPI nodes for mc-issue-reporter (automatically bridged by LuckPerms Forge).
 */
public final class IssueReporterPermissions {
    public static final String NODE_DOMAIN = "issuereporter";

    public static final PermissionNode<Boolean> USE = new PermissionNode<>(
            NODE_DOMAIN,
            "use",
            PermissionTypes.BOOLEAN,
            (player, playerUuid, contexts) -> true
    );

    private IssueReporterPermissions() {
    }

    @SubscribeEvent
    public static void onGatherPermissionNodes(PermissionGatherEvent.Nodes event) {
        event.addNodes(USE);
    }

    public static boolean canUse(ServerPlayer player) {
        return PermissionAPI.getPermission(player, USE);
    }
}
