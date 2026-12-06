package com.intelligentraji.issuereporter.api;

import com.google.gson.annotations.SerializedName;
import com.intelligentraji.mccore.player.PlayerContext;
import com.intelligentraji.mccore.player.PlayerSnapshot;

/**
 * JSON request contract for POST /api/v1/issues on mc-ai-sidecar.
 */
public record IssueReportRequest(
        @SerializedName("player_uuid") String playerUuid,
        @SerializedName("player_name") String playerName,
        @SerializedName("category_hint") String categoryHint,
        @SerializedName("raw_message") String rawMessage,
        @SerializedName("context") PlayerContext context
) {
    public static IssueReportRequest fromSnapshot(
            PlayerSnapshot snapshot,
            String categoryHint,
            String rawMessage
    ) {
        return new IssueReportRequest(
                snapshot.playerUuid(),
                snapshot.playerName(),
                categoryHint,
                rawMessage,
                snapshot.context()
        );
    }
}
