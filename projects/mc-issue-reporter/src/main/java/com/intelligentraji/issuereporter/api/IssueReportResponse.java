package com.intelligentraji.issuereporter.api;

import com.google.gson.annotations.SerializedName;

/**
 * Pure structured JSON response contract returned by POST /api/v1/issues on mc-ai-sidecar.
 */
public record IssueReportResponse(
        @SerializedName("outcome") String outcome,
        @SerializedName("issue_number") Integer issueNumber,
        @SerializedName("title") String title,
        @SerializedName("issue_state") String issueState,
        @SerializedName("status_summary") String statusSummary,
        @SerializedName("url") String url,
        @SerializedName("message") String message,
        @SerializedName("retry_after_seconds") Integer retryAfterSeconds
) {
    public static final String OUTCOME_CREATED = "created";
    public static final String OUTCOME_DUPLICATE = "duplicate";
    public static final String OUTCOME_NOT_AN_ISSUE = "not_an_issue";
    public static final String OUTCOME_RATE_LIMITED = "rate_limited";
}
