package com.intelligentraji.issuereporter.chat;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;

import com.intelligentraji.issuereporter.api.IssueReportResponse;
import java.util.List;
import java.util.stream.Stream;
import net.minecraft.network.chat.ClickEvent;
import net.minecraft.network.chat.Component;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;

class IssueChatRendererTest {
    @Test
    void renderOutcomeFormatsCreatedIssueWithClickableGithubLink() {
        IssueReportResponse response = new IssueReportResponse(
                IssueReportResponse.OUTCOME_CREATED,
                47,
                "Waystone teleport causes suffocation",
                "open",
                "Open",
                "https://github.com/intelligentRaji/minecraft-server/issues/47",
                "Issue #47 created",
                null);

        List<Component> lines = IssueChatRenderer.renderOutcome(response);

        assertEquals(1, lines.size());
        assertEquals(
                "[IssueReporter] Issue #47 created: Waystone teleport causes suffocation [Open on GitHub]",
                lines.get(0).getString());
        ClickEvent clickEvent = findClickEvent(lines.get(0));
        assertNotNull(clickEvent);
        assertEquals(ClickEvent.Action.OPEN_URL, clickEvent.getAction());
        assertEquals("https://github.com/intelligentRaji/minecraft-server/issues/47", clickEvent.getValue());
    }

    @Test
    void renderOutcomeCreatedOmitsLinkForUnsafeUrlAndHandlesBlankTitle() {
        IssueReportResponse response = new IssueReportResponse(
                IssueReportResponse.OUTCOME_CREATED, null, "   ", "open", "Open", "javascript:alert(1)", "   ", null);

        List<Component> lines = IssueChatRenderer.renderOutcome(response);

        assertEquals(1, lines.size());
        assertEquals(
                "[IssueReporter] Issue created: Report created", lines.get(0).getString());
        assertNull(findClickEvent(lines.get(0)));
    }

    @Test
    void renderOutcomeFormatsDuplicateIssueWithTwoLinesAndClickableLink() {
        IssueReportResponse response = new IssueReportResponse(
                IssueReportResponse.OUTCOME_DUPLICATE,
                14,
                "Waystone teleport underground",
                "open",
                "Open (in-progress) — Fix scheduled for next restart.",
                "https://github.com/intelligentRaji/minecraft-server/issues/14",
                "Already reported (#14).",
                null);

        List<Component> lines = IssueChatRenderer.renderOutcome(response);

        assertEquals(2, lines.size());
        assertEquals(
                "[IssueReporter] Already reported as #14 (Waystone teleport underground)",
                lines.get(0).getString());
        assertEquals(
                " • Status: Open (in-progress) — Fix scheduled for next restart. [View #14]",
                lines.get(1).getString());
        ClickEvent clickEvent = findClickEvent(lines.get(1));
        assertNotNull(clickEvent);
        assertEquals(ClickEvent.Action.OPEN_URL, clickEvent.getAction());
        assertEquals("https://github.com/intelligentRaji/minecraft-server/issues/14", clickEvent.getValue());
    }

    @Test
    void renderOutcomeDuplicateOmitsUnsafeUrlAndHandlesMissingTitleOrStatus() {
        IssueReportResponse response = new IssueReportResponse(
                IssueReportResponse.OUTCOME_DUPLICATE, null, "  ", "open", "  ", null, "  ", null);

        List<Component> lines = IssueChatRenderer.renderOutcome(response);

        assertEquals(2, lines.size());
        assertEquals(
                "[IssueReporter] Already reported as an existing issue",
                lines.get(0).getString());
        assertEquals(" • Status: Open", lines.get(1).getString());
        assertNull(findClickEvent(lines.get(1)));
    }

    @Test
    void renderOutcomeFormatsNotAnIssueGuidance() {
        IssueReportResponse response = new IssueReportResponse(
                IssueReportResponse.OUTCOME_NOT_AN_ISSUE,
                null,
                null,
                null,
                null,
                null,
                "Please use /issue only for server bugs or improvement ideas.",
                null);

        List<Component> lines = IssueChatRenderer.renderOutcome(response);

        assertEquals(1, lines.size());
        assertEquals(
                "[IssueReporter] Please use /issue only for server bugs or improvement ideas.",
                lines.get(0).getString());
    }

    @Test
    void renderOutcomeNotAnIssueUsesDefaultGuidanceWhenMessageBlank() {
        IssueReportResponse response = new IssueReportResponse(
                IssueReportResponse.OUTCOME_NOT_AN_ISSUE, null, null, null, null, null, "   ", null);

        List<Component> lines = IssueChatRenderer.renderOutcome(response);

        assertEquals(1, lines.size());
        assertEquals(
                "[IssueReporter] That looks like a gameplay question rather than a bug report. "
                        + "Please use /issue only for server bugs or improvement ideas.",
                lines.get(0).getString());
    }

    @ParameterizedTest
    @MethodSource("rateLimitedCases")
    void renderOutcomeFormatsRateLimitedMessagesWithoutDuplicateRetrySuffix(
            String message, Integer retryAfterSeconds, String expectedLine) {
        IssueReportResponse response = new IssueReportResponse(
                IssueReportResponse.OUTCOME_RATE_LIMITED, null, null, null, null, null, message, retryAfterSeconds);

        List<Component> lines = IssueChatRenderer.renderOutcome(response);

        assertEquals(1, lines.size());
        assertEquals(expectedLine, lines.get(0).getString());
    }

    private static Stream<Arguments> rateLimitedCases() {
        return Stream.of(
                Arguments.of("Cooldown active.", 45, "[IssueReporter] Cooldown active. (retry in 45s)"),
                Arguments.of("Wait 45s before retrying.", 45, "[IssueReporter] Wait 45s before retrying."),
                Arguments.of("Daily limit reached.", 0, "[IssueReporter] Daily limit reached."),
                Arguments.of("Daily limit reached.", null, "[IssueReporter] Daily limit reached."),
                Arguments.of(
                        "   ", 30, "[IssueReporter] Please wait before submitting another report. (retry in 30s)"));
    }

    @Test
    void renderOutcomeUnknownOutcomeRendersMessageOrFallsBackToUnavailable() {
        IssueReportResponse withMessage =
                new IssueReportResponse("future_state", null, null, null, null, null, "Queued for review.", null);

        List<Component> lines = IssueChatRenderer.renderOutcome(withMessage);

        assertEquals(1, lines.size());
        assertEquals("[IssueReporter] Queued for review.", lines.get(0).getString());
    }

    @Test
    void renderOutcomeUnknownOutcomeWithBlankMessageFallsBackToUnavailable() {
        IssueReportResponse blankUnknown =
                new IssueReportResponse("future_state", null, null, null, null, null, "   ", null);

        List<Component> lines = IssueChatRenderer.renderOutcome(blankUnknown);

        assertEquals(1, lines.size());
        assertEquals(
                IssueChatRenderer.serviceUnavailable().getString(), lines.get(0).getString());
    }

    @Test
    void renderOutcomeFallsBackToUnavailableWhenResponseNull() {
        List<Component> lines = IssueChatRenderer.renderOutcome(null);

        assertEquals(1, lines.size());
        assertEquals(
                IssueChatRenderer.serviceUnavailable().getString(), lines.get(0).getString());
    }

    @Test
    void renderOutcomeFallsBackToUnavailableWhenOutcomeNull() {
        IssueReportResponse response = new IssueReportResponse(null, null, null, null, null, null, "ignored", null);

        List<Component> lines = IssueChatRenderer.renderOutcome(response);

        assertEquals(1, lines.size());
        assertEquals(
                IssueChatRenderer.serviceUnavailable().getString(), lines.get(0).getString());
    }

    @ParameterizedTest
    @MethodSource("helpMessageCoordinateCases")
    void helpMessagesReflectCoordinatePrivacySetting(boolean includeCoords, String expectedFooter) {
        List<Component> lines = IssueChatRenderer.helpMessages(10, 500, includeCoords);

        assertEquals(5, lines.size());
        assertEquals(expectedFooter, lines.get(4).getString());
    }

    private static Stream<Arguments> helpMessageCoordinateCases() {
        return Stream.of(
                Arguments.of(
                        false,
                        " • Limits: 10–500 chars | Context attached: dimension, biome, held item, health (coordinates omitted)"),
                Arguments.of(
                        true,
                        " • Limits: 10–500 chars | Context attached: dimension, biome, coordinates, held item, health"));
    }

    @ParameterizedTest
    @MethodSource("helpMessageLimitCases")
    void helpMessagesIncludeConfiguredCooldownAndDailyCap(int cooldownSeconds, int dailyCap, String expectedFooter) {
        List<Component> lines = IssueChatRenderer.helpMessages(10, 500, false, cooldownSeconds, dailyCap);

        assertEquals(5, lines.size());
        assertEquals(expectedFooter, lines.get(4).getString());
    }

    private static Stream<Arguments> helpMessageLimitCases() {
        return Stream.of(
                Arguments.of(
                        0,
                        0,
                        " • Limits: 10–500 chars | Context attached: dimension, biome, held item, health (coordinates omitted)"),
                Arguments.of(
                        60,
                        0,
                        " • Limits: 10–500 chars | Cooldown: 60s | "
                                + "Context attached: dimension, biome, held item, health (coordinates omitted)"),
                Arguments.of(
                        0,
                        10,
                        " • Limits: 10–500 chars | Daily cap: 10/24h | "
                                + "Context attached: dimension, biome, held item, health (coordinates omitted)"),
                Arguments.of(
                        60,
                        10,
                        " • Limits: 10–500 chars | Cooldown: 60s | Daily cap: 10/24h | "
                                + "Context attached: dimension, biome, held item, health (coordinates omitted)"));
    }

    private static ClickEvent findClickEvent(Component root) {
        if (root.getStyle().getClickEvent() != null) {
            return root.getStyle().getClickEvent();
        }
        for (Component sibling : root.getSiblings()) {
            ClickEvent found = findClickEvent(sibling);
            if (found != null) {
                return found;
            }
        }
        return null;
    }
}
