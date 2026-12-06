package com.intelligentraji.mccore.sidecar;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParseException;
import com.google.gson.JsonParser;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.Objects;
import java.util.concurrent.CompletableFuture;

/**
 * Non-blocking JSON HTTP client for internal Docker network calls to mc-ai-sidecar.
 */
public final class SidecarHttpClient {
    public static final String TOKEN_HEADER = "X-Sidecar-Token";
    private static final int MAX_ERROR_BODY_CHARS = 300;
    private static final Gson DEFAULT_GSON = new GsonBuilder().serializeNulls().create();

    private final HttpClient httpClient;
    private final Gson gson;

    public SidecarHttpClient() {
        this(
                HttpClient.newBuilder()
                        .version(HttpClient.Version.HTTP_1_1)
                        .connectTimeout(java.time.Duration.ofMillis(SidecarConfig.DEFAULT_TIMEOUT_MS))
                        .build(),
                DEFAULT_GSON);
    }

    public SidecarHttpClient(HttpClient httpClient) {
        this(httpClient, DEFAULT_GSON);
    }

    public SidecarHttpClient(HttpClient httpClient, Gson gson) {
        this.httpClient = Objects.requireNonNull(httpClient, "httpClient must not be null");
        this.gson = Objects.requireNonNull(gson, "gson must not be null");
    }

    public <T> CompletableFuture<T> postJsonAsync(
            SidecarConfig config, String path, Object requestPayload, Class<T> responseType) {
        Objects.requireNonNull(config, "config must not be null");
        Objects.requireNonNull(requestPayload, "requestPayload must not be null");
        Objects.requireNonNull(responseType, "responseType must not be null");

        if (!config.isUrlConfigured()) {
            return CompletableFuture.failedFuture(new SidecarHttpException(
                    SidecarHttpException.NO_HTTP_STATUS, SidecarConfig.ENV_SIDECAR_URL + " is not configured."));
        }

        final URI uri;
        try {
            uri = URI.create(config.resolveUrl(path));
        } catch (IllegalArgumentException err) {
            return CompletableFuture.failedFuture(
                    new SidecarHttpException(SidecarHttpException.NO_HTTP_STATUS, "Invalid sidecar URL.", err));
        }

        String requestJson = gson.toJson(requestPayload);
        HttpRequest.Builder builder = HttpRequest.newBuilder(uri)
                .timeout(config.timeout())
                .header("Content-Type", "application/json; charset=utf-8")
                .header("Accept", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(requestJson, StandardCharsets.UTF_8));

        if (config.isTokenConfigured()) {
            builder.header(TOKEN_HEADER, config.token());
        }

        return httpClient
                .sendAsync(builder.build(), HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8))
                .handle((response, throwable) -> {
                    if (throwable != null) {
                        Throwable cause = throwable.getCause() != null ? throwable.getCause() : throwable;
                        throw new SidecarHttpException(SidecarHttpException.NO_HTTP_STATUS, cause.getMessage(), cause);
                    }
                    return parseResponse(response, responseType);
                });
    }

    private <T> T parseResponse(HttpResponse<String> response, Class<T> responseType) {
        int status = response.statusCode();
        String body = response.body() == null ? "" : response.body();
        if (status < 200 || status >= 300) {
            throw new SidecarHttpException(status, extractErrorDetail(body));
        }
        try {
            T parsed = gson.fromJson(body, responseType);
            if (parsed == null) {
                throw new SidecarHttpException(status, "Sidecar returned an empty JSON response.");
            }
            return parsed;
        } catch (JsonParseException err) {
            throw new SidecarHttpException(status, "Sidecar returned malformed JSON.", err);
        }
    }

    static String extractErrorDetail(String body) {
        if (body == null || body.isBlank()) {
            return "";
        }
        try {
            JsonElement parsed = JsonParser.parseString(body);
            if (parsed.isJsonObject()) {
                JsonObject obj = parsed.getAsJsonObject();
                JsonElement detail = obj.get("detail");
                if (detail != null && detail.isJsonPrimitive()) {
                    return detail.getAsString();
                }
            }
        } catch (JsonParseException ignored) {
            // Fall back to truncated raw error body below.
        }
        String trimmed = body.trim();
        return trimmed.length() <= MAX_ERROR_BODY_CHARS ? trimmed : trimmed.substring(0, MAX_ERROR_BODY_CHARS);
    }
}
