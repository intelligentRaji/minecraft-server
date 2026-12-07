package com.intelligentraji.mccore.sidecar;

/**
 * Typed exception raised when a sidecar HTTP request fails, times out, or returns an error status.
 */
public final class SidecarHttpException extends RuntimeException {
    private static final long serialVersionUID = 1L;
    public static final int NO_HTTP_STATUS = -1;

    private final int statusCode;
    private final String detail;

    public SidecarHttpException(int statusCode, String detail) {
        super(formatMessage(statusCode, detail));
        this.statusCode = statusCode;
        this.detail = detail == null ? "" : detail;
    }

    public SidecarHttpException(int statusCode, String detail, Throwable cause) {
        super(formatMessage(statusCode, detail), cause);
        this.statusCode = statusCode;
        this.detail = detail == null ? "" : detail;
    }

    public int statusCode() {
        return statusCode;
    }

    public String detail() {
        return detail;
    }

    private static String formatMessage(int statusCode, String detail) {
        String suffix = (detail == null || detail.isBlank()) ? "No detail provided." : detail;
        if (statusCode == NO_HTTP_STATUS) {
            return "Sidecar HTTP transport failure: " + suffix;
        }
        return "Sidecar HTTP " + statusCode + ": " + suffix;
    }
}
