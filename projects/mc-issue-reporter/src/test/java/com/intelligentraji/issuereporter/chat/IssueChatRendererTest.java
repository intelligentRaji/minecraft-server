package com.intelligentraji.issuereporter.chat;

import com.intelligentraji.issuereporter.api.IssueReportResponse;
import net.minecraft.network.chat.ClickEvent;
import net.minecraft.network.chat.Component;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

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
                null
        );

        List<Component> lines = IssueChatRenderer.renderOutcome(response);

        assertEquals(1, lines.size());
        String text = lines.get(0).getString();
        assertTrue(text.contains("[IssueReporter]"));
        assertTrue(text.contains("Issue #47 created: Waystone teleport causes suffocation"));
        assertTrue(text.contains("[Open on GitHub]"));
        ClickEvent clickEvent = findClickEvent(lines.get(0));
        assertNotNull(clickEvent);
        assertEquals(ClickEvent.Action.OPEN_URL, clickEvent.getAction());
        assertEquals("https://github.com/intelligentRaji/minecraft-server/issues/47", clickEvent.getValue());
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
                null
        );

        List<Component> lines = IssueChatRenderer.renderOutcome(response);

        assertEquals(2, lines.size());
        assertTrue(lines.get(0).getString().contains("Already reported as #14 (Waystone teleport underground)"));
        assertTrue(lines.get(1).getString().contains("Status: Open (in-progress) — Fix scheduled for next restart."));
        assertTrue(lines.get(1).getString().contains("[View #14]"));
        ClickEvent clickEvent = findClickEvent(lines.get(1));
        assertNotNull(clickEvent);
        assertEquals("https://github.com/intelligentRaji/minecraft-server/issues/14", clickEvent.getValue());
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
                "Try /ask for boss help!",
                null
        );

        List<Component> lines = IssueChatRenderer.renderOutcome(response);

        assertEquals(1, lines.size());
        assertEquals("[IssueReporter] Try /ask for boss help!", lines.get(0).getString());
    }

    @Test
    void renderOutcomeFormatsRateLimitedWithRetryAfter() {
        IssueReportResponse response = new IssueReportResponse(
                IssueReportResponse.OUTCOME_RATE_LIMITED,
                null,
                null,
                null,
                null,
                null,
                "Cooldown active.",
                45
        );

        List<Component> lines = IssueChatRenderer.renderOutcome(response);

        assertEquals(1, lines.size());
        assertEquals("[IssueReporter] Cooldown active. (retry in 45s)", lines.get(0).getString());
    }

    @Test
    void renderOutcomeFallsBackToUnavailableWhenResponseNull() {
        List<Component> lines = IssueChatRenderer.renderOutcome(null);

        assertEquals(1, lines.size());
        assertTrue(lines.get(0).getString().contains("temporarily unavailable"));
    }

    @Test
    void helpMessagesReflectCoordinatePrivacySetting() {
        List<Component> withoutCoords = IssueChatRenderer.helpMessages(10, 500, false);
        List<Component> withCoords = IssueChatRenderer.helpMessages(10, 500, true);

        assertTrue(withoutCoords.get(withoutCoords.size() - 1).getString().contains("coordinates omitted"));
        assertTrue(withCoords.get(withCoords.size() - 1).getString().contains("coordinates,"));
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
