package com.intelligentraji.mccore;

import net.minecraftforge.fml.IExtensionPoint;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.javafmlmod.FMLJavaModLoadingContext;
import net.minecraftforge.network.NetworkConstants;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Shared server-only Forge library mod entrypoint.
 */
@Mod(McCoreMod.MOD_ID)
public final class McCoreMod {
    public static final String MOD_ID = "mccore";
    private static final Logger LOGGER = LoggerFactory.getLogger(McCoreMod.class);

    public McCoreMod(FMLJavaModLoadingContext context) {
        context.registerExtensionPoint(
                IExtensionPoint.DisplayTest.class,
                () -> new IExtensionPoint.DisplayTest(
                        () -> NetworkConstants.IGNORESERVERONLY,
                        (remoteVersion, isFromServer) -> true
                )
        );
        LOGGER.info("MC Core server-only library initialized.");
    }
}
