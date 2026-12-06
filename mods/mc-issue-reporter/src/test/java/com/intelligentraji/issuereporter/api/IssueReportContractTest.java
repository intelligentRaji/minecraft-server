package com.intelligentraji.issuereporter.api;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.intelligentraji.mccore.player.PlayerContext;
import com.intelligentraji.mccore.player.PlayerCoordinates;
import com.intelligentraji.mccore.player.PlayerSnapshot;
import org.junit.jupiter.api.Test;

class IssueReportContractTest {
    private static final Gson GSON = new GsonBuilder().serializeNulls().create();

    @Test
    void issueReportRequestMatchesSidecarJsonSchema() {
        PlayerSnapshot snapshot = new PlayerSnapshot(
                "069a79f4-44e9-4726-a5be-fca90e38aaf5",
                "Wakaria",
                new PlayerContext(
                        "twilightforest:twilight_forest",
                        "twilightforest:firefly_forest",
                        "waystones:warp_stone",
                        14.0f,
                        "survival",
                        new PlayerCoordinates(120, 64, -340),
                        "Forge 1.20.1 (47.4.28)"));
        IssueReportRequest request = IssueReportRequest.fromSnapshot(snapshot, "bug", "waystone teleports underground");

        JsonObject json = JsonParser.parseString(GSON.toJson(request)).getAsJsonObject();

        assertEquals(
                "069a79f4-44e9-4726-a5be-fca90e38aaf5", json.get("player_uuid").getAsString());
        assertEquals("Wakaria", json.get("player_name").getAsString());
        assertEquals("bug", json.get("category_hint").getAsString());
        assertEquals("waystone teleports underground", json.get("raw_message").getAsString());
        JsonObject ctx = json.getAsJsonObject("context");
        assertEquals("twilightforest:twilight_forest", ctx.get("dimension").getAsString());
        assertEquals(120, ctx.getAsJsonObject("coordinates").get("x").getAsInt());
    }

    @Test
    void issueReportResponseDeserializesSidecarJsonContract() {
        String sidecarJson =
                """
                {
                  "outcome": "duplicate",
                  "issue_number": 14,
                  "title": "Waystone bug",
                  "issue_state": "open",
                  "status_summary": "Open (in-progress)",
                  "url": "https://github.com/intelligentRaji/minecraft-server/issues/14",
                  "message": "Already reported (#14).",
                  "retry_after_seconds": null
                }
                """;

        IssueReportResponse response = GSON.fromJson(sidecarJson, IssueReportResponse.class);

        assertEquals("duplicate", response.outcome());
        assertEquals(14, response.issueNumber());
        assertEquals("Waystone bug", response.title());
        assertEquals("open", response.issueState());
        assertEquals("Open (in-progress)", response.statusSummary());
        assertEquals("https://github.com/intelligentRaji/minecraft-server/issues/14", response.url());
        assertEquals("Already reported (#14).", response.message());
        assertNull(response.retryAfterSeconds());
    }
}
