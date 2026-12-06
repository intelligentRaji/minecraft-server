package com.intelligentraji.issuereporter.config;

import com.intelligentraji.mccore.sidecar.SidecarConfig;
import net.minecraftforge.common.ForgeConfigSpec;

/**
 * Non-secret Forge TOML configuration for mc-issue-reporter.
 * AI_SIDECAR_TOKEN is strictly read from environment variables and never persisted to TOML.
 */
public final class IssueReporterConfig {
    public static final int DEFAULT_MIN_MESSAGE_LENGTH = 10;
    public static final int DEFAULT_MAX_MESSAGE_LENGTH = 500;

    public static final ForgeConfigSpec SPEC;
    public static final ForgeConfigSpec.ConfigValue<String> SIDECAR_URL;
    public static final ForgeConfigSpec.IntValue TIMEOUT_MS;
    public static final ForgeConfigSpec.BooleanValue INCLUDE_COORDINATES;
    public static final ForgeConfigSpec.IntValue MIN_MESSAGE_LENGTH;
    public static final ForgeConfigSpec.IntValue MAX_MESSAGE_LENGTH;

    static {
        ForgeConfigSpec.Builder builder = new ForgeConfigSpec.Builder();

        builder.comment("Connection settings for mc-ai-sidecar (AI_SIDECAR_URL env var overrides sidecarUrl).")
                .push("sidecar");
        SIDECAR_URL = builder.comment(
                        "Fallback base URL of mc-ai-sidecar when AI_SIDECAR_URL environment variable is unset.")
                .define("sidecarUrl", SidecarConfig.DEFAULT_BASE_URL);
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

        SPEC = builder.build();
    }

    private IssueReporterConfig() {}

    public static SidecarConfig resolveSidecarConfig() {
        return SidecarConfig.fromEnvironment(SIDECAR_URL.get(), TIMEOUT_MS.get());
    }
}
