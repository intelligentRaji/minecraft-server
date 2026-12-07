package com.intelligentraji.issuereporter.command;

import com.intelligentraji.issuereporter.api.IssueReportRequest;
import com.intelligentraji.issuereporter.api.IssueReportResponse;
import com.intelligentraji.issuereporter.chat.IssueChatRenderer;
import com.intelligentraji.issuereporter.config.IssueReporterConfig;
import com.intelligentraji.issuereporter.permissions.IssueReporterPermissions;
import com.intelligentraji.mccore.chat.ChatHelper;
import com.intelligentraji.mccore.player.PlayerContextExtractor;
import com.intelligentraji.mccore.player.PlayerSnapshot;
import com.intelligentraji.mccore.sidecar.SidecarConfig;
import com.intelligentraji.mccore.sidecar.SidecarHttpClient;
import com.intelligentraji.mccore.sidecar.SidecarHttpException;
import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.arguments.StringArgumentType;
import com.mojang.brigadier.builder.LiteralArgumentBuilder;
import com.mojang.brigadier.context.CommandContext;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CompletionException;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.network.chat.Component;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;
import net.minecraftforge.event.RegisterCommandsEvent;
import net.minecraftforge.eventbus.api.SubscribeEvent;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Brigadier /issue command tree (/issue, /issue bug, /issue idea, /issue help).
 */
public final class IssueCommand {
    public static final String ISSUES_ENDPOINT_PATH = "/api/v1/issues";
    public static final String CATEGORY_BUG = "bug";
    public static final String CATEGORY_ENHANCEMENT = "enhancement";
    private static final int HTTP_UNPROCESSABLE_ENTITY = 422;
    private static final Logger LOGGER = LoggerFactory.getLogger(IssueCommand.class);

    private static final SidecarHttpClient SHARED_HTTP_CLIENT = new SidecarHttpClient();
    private static final IssueRateLimiter SHARED_RATE_LIMITER = new IssueRateLimiter();

    @FunctionalInterface
    public interface ReportExecutor {
        int submit(CommandSourceStack source, String categoryHint, String rawDescription);
    }

    @FunctionalInterface
    public interface HelpExecutor {
        int showHelp(CommandSourceStack source);
    }

    private IssueCommand() {}

    @SubscribeEvent
    public static void onRegisterCommands(RegisterCommandsEvent event) {
        register(event.getDispatcher(), IssueCommand::handleReport, IssueCommand::handleHelp);
    }

    public static void register(
            CommandDispatcher<CommandSourceStack> dispatcher,
            ReportExecutor reportExecutor,
            HelpExecutor helpExecutor) {
        dispatcher.register(buildCommandTree(reportExecutor, helpExecutor));
    }

    public static LiteralArgumentBuilder<CommandSourceStack> buildCommandTree(
            ReportExecutor reportExecutor, HelpExecutor helpExecutor) {
        return Commands.literal("issue")
                .executes(ctx -> helpExecutor.showHelp(ctx.getSource()))
                .then(Commands.literal("help")
                        .executes(ctx -> helpExecutor.showHelp(ctx.getSource()))
                        .then(Commands.argument("description", StringArgumentType.greedyString())
                                .executes(ctx -> reportExecutor.submit(
                                        ctx.getSource(),
                                        null,
                                        "help " + StringArgumentType.getString(ctx, "description")))))
                .then(Commands.literal("bug")
                        .executes(ctx -> helpExecutor.showHelp(ctx.getSource()))
                        .then(Commands.argument("description", StringArgumentType.greedyString())
                                .executes(ctx -> submitArgument(ctx, CATEGORY_BUG, reportExecutor))))
                .then(Commands.literal("idea")
                        .executes(ctx -> helpExecutor.showHelp(ctx.getSource()))
                        .then(Commands.argument("description", StringArgumentType.greedyString())
                                .executes(ctx -> submitArgument(ctx, CATEGORY_ENHANCEMENT, reportExecutor))))
                .then(Commands.argument("description", StringArgumentType.greedyString())
                        .executes(ctx -> submitArgument(ctx, null, reportExecutor)));
    }

    private static int submitArgument(
            CommandContext<CommandSourceStack> ctx, String categoryHint, ReportExecutor reportExecutor) {
        String description = StringArgumentType.getString(ctx, "description");
        return reportExecutor.submit(ctx.getSource(), categoryHint, description);
    }

    private static int handleHelp(CommandSourceStack source) {
        List<Component> lines = IssueChatRenderer.helpMessages(
                IssueReporterConfig.MIN_MESSAGE_LENGTH.get(),
                IssueReporterConfig.MAX_MESSAGE_LENGTH.get(),
                IssueReporterConfig.INCLUDE_COORDINATES.get(),
                IssueReporterConfig.COOLDOWN_SECONDS.get(),
                IssueReporterConfig.DAILY_REQUEST_LIMIT.get());
        if (source.getEntity() instanceof ServerPlayer player) {
            ChatHelper.sendImmediateLines(player, lines);
        } else {
            for (Component line : lines) {
                source.sendSuccess(() -> line, false);
            }
        }
        return 1;
    }

    private static int handleReport(CommandSourceStack source, String categoryHint, String rawDescription) {
        if (!(source.getEntity() instanceof ServerPlayer player)) {
            source.sendFailure(IssueChatRenderer.playerOnlyError());
            return 0;
        }
        if (!IssueReporterPermissions.canUse(player)) {
            ChatHelper.sendImmediate(player, IssueChatRenderer.permissionDenied());
            return 0;
        }

        int minLen = IssueReporterConfig.MIN_MESSAGE_LENGTH.get();
        int maxLen = IssueReporterConfig.MAX_MESSAGE_LENGTH.get();
        IssueMessageValidator.ValidationResult validation =
                IssueMessageValidator.validate(rawDescription, minLen, maxLen);
        if (!validation.valid()) {
            ChatHelper.sendImmediate(player, IssueChatRenderer.validationError(validation.errorMessage()));
            return 0;
        }

        SidecarConfig sidecarConfig = IssueReporterConfig.resolveSidecarConfig();
        if (!sidecarConfig.isConfigured()) {
            LOGGER.warn(
                    "Sidecar env config incomplete (urlConfigured={}, tokenConfigured={}); rejecting /issue from {}",
                    sidecarConfig.isUrlConfigured(),
                    sidecarConfig.isTokenConfigured(),
                    player.getGameProfile().getName());
            ChatHelper.sendImmediate(player, IssueChatRenderer.serviceUnavailable());
            return 0;
        }

        UUID playerUuid = player.getUUID();
        IssueRateLimiter.CheckResult rateCheck = SHARED_RATE_LIMITER.tryAcquire(
                playerUuid,
                IssueReporterConfig.COOLDOWN_SECONDS.get(),
                IssueReporterConfig.DAILY_REQUEST_LIMIT.get(),
                IssueReporterConfig.BLOCK_CONCURRENT_REQUESTS.get());
        if (!rateCheck.allowed()) {
            ChatHelper.sendImmediate(
                    player, IssueChatRenderer.rateLimited(rateCheck.denialMessage(), rateCheck.retryAfterSeconds()));
            return 0;
        }

        boolean includeCoords = IssueReporterConfig.INCLUDE_COORDINATES.get();
        PlayerSnapshot snapshot = PlayerContextExtractor.extract(player, includeCoords);
        IssueReportRequest payload =
                IssueReportRequest.fromSnapshot(snapshot, categoryHint, validation.sanitizedMessage());

        ChatHelper.sendImmediate(player, IssueChatRenderer.checkingMessage());

        MinecraftServer server = player.getServer();
        String playerName = snapshot.playerName();

        try {
            SHARED_HTTP_CLIENT
                    .postJsonAsync(sidecarConfig, ISSUES_ENDPOINT_PATH, payload, IssueReportResponse.class)
                    .whenComplete((response, throwable) -> {
                        SHARED_RATE_LIMITER.releaseInFlight(playerUuid);
                        if (throwable != null) {
                            List<Component> errorLines = mapFailureToChat(playerName, throwable);
                            ChatHelper.sendPrivateLines(server, playerUuid, errorLines);
                            return;
                        }
                        ChatHelper.sendPrivateLines(server, playerUuid, IssueChatRenderer.renderOutcome(response));
                    });
        } catch (RuntimeException err) {
            SHARED_RATE_LIMITER.releaseInFlight(playerUuid);
            throw err;
        }

        return 1;
    }

    static List<Component> mapFailureToChat(String playerName, Throwable throwable) {
        Throwable cause = (throwable instanceof CompletionException && throwable.getCause() != null)
                ? throwable.getCause()
                : throwable;
        if (cause instanceof SidecarHttpException httpErr) {
            LOGGER.warn(
                    "Sidecar /issue call failed for player={} (status={}): {}",
                    playerName,
                    httpErr.statusCode(),
                    httpErr.detail());
            if (httpErr.statusCode() == HTTP_UNPROCESSABLE_ENTITY
                    && !httpErr.detail().isBlank()) {
                return List.of(IssueChatRenderer.validationError(httpErr.detail()));
            }
            return List.of(IssueChatRenderer.serviceUnavailable());
        }
        LOGGER.warn("Unexpected error during /issue call for player={}", playerName, cause);
        return List.of(IssueChatRenderer.serviceUnavailable());
    }
}
