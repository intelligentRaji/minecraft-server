package com.intelligentraji.issuereporter;

import com.intelligentraji.issuereporter.command.IssueCommand;
import com.intelligentraji.issuereporter.config.IssueReporterConfig;
import com.intelligentraji.issuereporter.permissions.IssueReporterPermissions;
import net.minecraftforge.common.MinecraftForge;
import net.minecraftforge.fml.IExtensionPoint;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.config.ModConfig;
import net.minecraftforge.fml.javafmlmod.FMLJavaModLoadingContext;
import net.minecraftforge.network.NetworkConstants;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Server-only Forge 1.20.1 mod entrypoint registering /issue Brigadier commands, config, and permissions.
 */
@Mod(IssueReporterMod.MOD_ID)
public final class IssueReporterMod {
    public static final String MOD_ID = "mcissuereporter";
    private static final Logger LOGGER = LoggerFactory.getLogger(IssueReporterMod.class);

    public IssueReporterMod(FMLJavaModLoadingContext context) {
        context.registerExtensionPoint(
                IExtensionPoint.DisplayTest.class,
                () -> new IExtensionPoint.DisplayTest(
                        () -> NetworkConstants.IGNORESERVERONLY,
                        (remoteVersion, isFromServer) -> true
                )
        );
        context.registerConfig(ModConfig.Type.COMMON, IssueReporterConfig.SPEC);

        MinecraftForge.EVENT_BUS.register(IssueReporterPermissions.class);
        MinecraftForge.EVENT_BUS.register(IssueCommand.class);

        LOGGER.info("MC Issue Reporter initialized.");
    }
}
