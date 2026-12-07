package com.intelligentraji.issuereporter.chat;

import com.intelligentraji.issuereporter.api.IssueReportResponse;
import com.intelligentraji.mccore.chat.ChatHelper;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;

/**
 * Pure Tellraw component renderer translating structured IssueReportResponse data into chat output.
 */
public final class IssueChatRenderer {
    public static final String PREFIX_LABEL = "IssueReporter";
    private static final String DEFAULT_NOT_AN_ISSUE = "That looks like a gameplay question rather than a bug report. "
            + "Please use /issue only for server bugs or improvement ideas.";

    private IssueChatRenderer() {}

    public static MutableComponent checkingMessage() {
        return Component.literal("[" + PREFIX_LABEL + "] Checking existing issues and formatting your report...")
                .withStyle(ChatFormatting.GRAY);
    }

    public static MutableComponent permissionDenied() {
        return ChatHelper.prefix(PREFIX_LABEL, ChatFormatting.GOLD)
                .append(Component.literal("You do not have permission to use /issue.")
                        .withStyle(ChatFormatting.RED));
    }

    public static MutableComponent playerOnlyError() {
        return ChatHelper.prefix(PREFIX_LABEL, ChatFormatting.GOLD)
                .append(Component.literal("Only in-game players can run /issue.")
                        .withStyle(ChatFormatting.RED));
    }

    public static MutableComponent validationError(String detail) {
        return ChatHelper.prefix(PREFIX_LABEL, ChatFormatting.GOLD)
                .append(Component.literal(detail).withStyle(ChatFormatting.RED));
    }

    public static MutableComponent serviceUnavailable() {
        return Component.literal("[" + PREFIX_LABEL
                        + "] Issue reporting service is temporarily unavailable. Please try again later.")
                .withStyle(ChatFormatting.RED);
    }

    public static MutableComponent rateLimited(String message, Integer retryAfterSeconds) {
        String baseMessage = nonBlank(message, "Please wait before submitting another report.");
        String text =
                (retryAfterSeconds != null && retryAfterSeconds > 0 && !baseMessage.contains(retryAfterSeconds + "s"))
                        ? baseMessage + " (retry in " + retryAfterSeconds + "s)"
                        : baseMessage;
        return ChatHelper.prefix(PREFIX_LABEL, ChatFormatting.GOLD)
                .append(Component.literal(text).withStyle(ChatFormatting.YELLOW));
    }

    public static List<Component> helpMessages(int minLen, int maxLen, boolean includeCoords) {
        return helpMessages(minLen, maxLen, includeCoords, 0, 0);
    }

    public static List<Component> helpMessages(
            int minLen, int maxLen, boolean includeCoords, int cooldownSeconds, int dailyRequestLimit) {
        String coordsNote = includeCoords
                ? "dimension, biome, coordinates, held item, health"
                : "dimension, biome, held item, health (coordinates omitted)";
        StringBuilder limitsSummary = new StringBuilder(" • Limits: ")
                .append(minLen)
                .append("–")
                .append(maxLen)
                .append(" chars");
        if (cooldownSeconds > 0) {
            limitsSummary.append(" | Cooldown: ").append(cooldownSeconds).append("s");
        }
        if (dailyRequestLimit > 0) {
            limitsSummary.append(" | Daily cap: ").append(dailyRequestLimit).append("/24h");
        }
        limitsSummary.append(" | Context attached: ").append(coordsNote);
        return List.of(
                ChatHelper.prefix(PREFIX_LABEL, ChatFormatting.GOLD)
                        .append(Component.literal("In-game GitHub issue reporter:")
                                .withStyle(ChatFormatting.WHITE)),
                Component.literal(" • /issue <description>")
                        .withStyle(ChatFormatting.YELLOW)
                        .append(Component.literal(" — Report a bug or suggestion")
                                .withStyle(ChatFormatting.GRAY)),
                Component.literal(" • /issue bug <description>")
                        .withStyle(ChatFormatting.YELLOW)
                        .append(Component.literal(" — Report a bug explicitly").withStyle(ChatFormatting.GRAY)),
                Component.literal(" • /issue idea <description>")
                        .withStyle(ChatFormatting.YELLOW)
                        .append(Component.literal(" — Submit a feature idea").withStyle(ChatFormatting.GRAY)),
                Component.literal(limitsSummary.toString()).withStyle(ChatFormatting.DARK_GRAY));
    }

    public static List<Component> renderOutcome(IssueReportResponse response) {
        if (response == null || response.outcome() == null) {
            return List.of(serviceUnavailable());
        }
        return switch (response.outcome()) {
            case IssueReportResponse.OUTCOME_CREATED -> renderCreated(response);
            case IssueReportResponse.OUTCOME_DUPLICATE -> renderDuplicate(response);
            case IssueReportResponse.OUTCOME_NOT_AN_ISSUE -> renderNotAnIssue(response);
            case IssueReportResponse.OUTCOME_RATE_LIMITED -> renderRateLimited(response);
            default -> renderFallback(response);
        };
    }

    private static List<Component> renderCreated(IssueReportResponse response) {
        String issueLabel = response.issueNumber() != null ? "Issue #" + response.issueNumber() : "Issue";
        String title = nonBlank(response.title(), nonBlank(response.message(), "Report created"));

        MutableComponent line = ChatHelper.prefix(PREFIX_LABEL, ChatFormatting.GOLD)
                .append(Component.literal(issueLabel + " created: ").withStyle(ChatFormatting.GREEN))
                .append(Component.literal(title).withStyle(ChatFormatting.WHITE));

        if (ChatHelper.isSafeHttpUrl(response.url())) {
            line.append(Component.literal(" "))
                    .append(ChatHelper.clickableLink("[Open on GitHub]", response.url(), "Click to open in browser"));
        }
        return List.of(line);
    }

    private static List<Component> renderDuplicate(IssueReportResponse response) {
        String issueRef = response.issueNumber() != null ? "#" + response.issueNumber() : "an existing issue";
        String title = nonBlank(response.title(), "");

        MutableComponent header = ChatHelper.prefix(PREFIX_LABEL, ChatFormatting.GOLD)
                .append(Component.literal("Already reported as " + issueRef).withStyle(ChatFormatting.YELLOW));
        if (!title.isEmpty()) {
            header.append(Component.literal(" (" + title + ")").withStyle(ChatFormatting.WHITE));
        }

        String status = nonBlank(response.statusSummary(), nonBlank(response.message(), "Open"));
        MutableComponent details = Component.literal(" • Status: ")
                .withStyle(ChatFormatting.GRAY)
                .append(Component.literal(status).withStyle(ChatFormatting.WHITE));

        if (ChatHelper.isSafeHttpUrl(response.url())) {
            String linkText =
                    response.issueNumber() != null ? "[View #" + response.issueNumber() + "]" : "[View on GitHub]";
            details.append(Component.literal(" "))
                    .append(ChatHelper.clickableLink(linkText, response.url(), "Click to view issue on GitHub"));
        }

        List<Component> lines = new ArrayList<>(2);
        lines.add(header);
        lines.add(details);
        return lines;
    }

    private static List<Component> renderNotAnIssue(IssueReportResponse response) {
        String guidance = nonBlank(response.message(), DEFAULT_NOT_AN_ISSUE);
        return List.of(ChatHelper.prefix(PREFIX_LABEL, ChatFormatting.GOLD)
                .append(Component.literal(guidance).withStyle(ChatFormatting.AQUA)));
    }

    private static List<Component> renderRateLimited(IssueReportResponse response) {
        return List.of(rateLimited(response.message(), response.retryAfterSeconds()));
    }

    private static List<Component> renderFallback(IssueReportResponse response) {
        String text = nonBlank(response.message(), "");
        if (text.isEmpty()) {
            return List.of(serviceUnavailable());
        }
        return List.of(ChatHelper.prefix(PREFIX_LABEL, ChatFormatting.GOLD)
                .append(Component.literal(text).withStyle(ChatFormatting.GRAY)));
    }

    private static String nonBlank(String value, String fallback) {
        if (value == null) {
            return fallback;
        }
        String trimmed = value.trim();
        return trimmed.isEmpty() ? fallback : trimmed;
    }
}
