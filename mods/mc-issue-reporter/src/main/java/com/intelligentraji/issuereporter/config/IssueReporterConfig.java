package com.intelligentraji.issuereporter.config;

import com.intelligentraji.mccore.sidecar.SidecarConfig;
import net.minecraftforge.common.ForgeConfigSpec;

/**
 * Non-secret Forge TOML configuration for mc-issue-reporter.
 * AI_SIDECAR_URL and AI_SIDECAR_TOKEN are strictly read from environment variables and never stored in TOML.
 */
public final class IssueReporterConfig {
    public static final int DEFAULT_MIN_MESSAGE_LENGTH = 10;
    public static final int DEFAULT_MAX_MESSAGE_LENGTH = 500;
    public static final int DEFAULT_COOLDOWN_SECONDS = 60;
    public static final int MAX_COOLDOWN_SECONDS = 3600;
    public static final int DEFAULT_DAILY_REQUEST_LIMIT = 10;
    public static final int MAX_DAILY_REQUEST_LIMIT = 100;

    public static final ForgeConfigSpec SPEC;
    public static final ForgeConfigSpec.IntValue TIMEOUT_MS;
    public static final ForgeConfigSpec.BooleanValue INCLUDE_COORDINATES;
    public static final ForgeConfigSpec.IntValue MIN_MESSAGE_LENGTH;
    public static final ForgeConfigSpec.IntValue MAX_MESSAGE_LENGTH;
    public static final ForgeConfigSpec.IntValue COOLDOWN_SECONDS;
    public static final ForgeConfigSpec.IntValue DAILY_REQUEST_LIMIT;
    public static final ForgeConfigSpec.BooleanValue BLOCK_CONCURRENT_REQUESTS;

    static {
        ForgeConfigSpec.Builder builder = new ForgeConfigSpec.Builder();

        builder.comment("HTTP client tuning for mc-ai-sidecar (AI_SIDECAR_URL and AI_SIDECAR_TOKEN come from env).")
                .push("sidecar");
        TIMEOUT_MS = builder.comment("HTTP request timeout in milliseconds.")
                .defineInRange(
                        "timeoutMs",
                        SidecarConfig.DEFAULT_TIMEOUT_MS,
                        SidecarConfig.MIN_TIMEOUT_MS,
                        SidecarConfig.MAX_TIMEOUT_MS);
        builder.pop();

        builder.comment("Privacy and validation settings for /issue reports.").push("reporting");
        INCLUDE_COORDINATES = builder.comment(
                        "Attach exact player block coordinates to issue context (default false for public repos).")
                .define("includeCoordinates", false);
        MIN_MESSAGE_LENGTH = builder.comment("Minimum non-whitespace length of a /issue description.")
                .defineInRange("minMessageLength", DEFAULT_MIN_MESSAGE_LENGTH, 1, 200);
        MAX_MESSAGE_LENGTH = builder.comment("Maximum length of a /issue description.")
                .defineInRange("maxMessageLength", DEFAULT_MAX_MESSAGE_LENGTH, 50, 2000);
        builder.pop();

        builder.comment("Mod-side per-player rate limits enforced before calling mc-ai-sidecar.")
                .push("limits");
        COOLDOWN_SECONDS = builder.comment(
                        "Minimum wait in seconds between /issue submissions per player (0 disables mod-side cooldown).")
                .defineInRange("cooldownSeconds", DEFAULT_COOLDOWN_SECONDS, 0, MAX_COOLDOWN_SECONDS);
        DAILY_REQUEST_LIMIT = builder.comment(
                        "Maximum /issue submissions per player per 24 hours (0 disables mod-side daily cap).")
                .defineInRange("dailyRequestLimit", DEFAULT_DAILY_REQUEST_LIMIT, 0, MAX_DAILY_REQUEST_LIMIT);
        BLOCK_CONCURRENT_REQUESTS = builder.comment(
                        "Reject a second /issue from the same player while their previous request is still in-flight.")
                .define("blockConcurrentRequests", true);
        builder.pop();

        SPEC = builder.build();
    }

    private IssueReporterConfig() {}

    public static SidecarConfig resolveSidecarConfig() {
        return SidecarConfig.fromEnvironment(TIMEOUT_MS.get());
    }
}
