package com.intelligentraji.mccore.sidecar;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonParseException;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.http.HttpClient;
import java.net.http.HttpTimeoutException;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;
import java.util.stream.Stream;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import org.junit.jupiter.params.provider.ValueSource;

@Timeout(10)
class SidecarHttpClientTest {
    private static final SidecarHttpClient CLIENT = new SidecarHttpClient(HttpClient.newBuilder()
            .version(HttpClient.Version.HTTP_1_1)
            .proxy(HttpClient.Builder.NO_PROXY)
            .build());

    private HttpServer server;
    private CountDownLatch releaseHandler;

    private record EchoPayload(String message) {}

    private record EchoResponse(String outcome, int count) {}

    @AfterEach
    void tearDown() {
        if (releaseHandler != null) {
            releaseHandler.countDown();
            releaseHandler = null;
        }
        if (server != null) {
            server.stop(0);
            server = null;
        }
    }

    @Test
    void postJsonAsyncSendsHeadersAndParsesJsonResponse() throws Exception {
        AtomicReference<String> receivedMethod = new AtomicReference<>();
        AtomicReference<String> receivedToken = new AtomicReference<>();
        AtomicReference<String> receivedContentType = new AtomicReference<>();
        AtomicReference<String> receivedAccept = new AtomicReference<>();
        AtomicReference<String> receivedBody = new AtomicReference<>();

        startServer(exchange -> {
            receivedMethod.set(exchange.getRequestMethod());
            receivedToken.set(exchange.getRequestHeaders().getFirst(SidecarHttpClient.TOKEN_HEADER));
            receivedContentType.set(exchange.getRequestHeaders().getFirst("Content-Type"));
            receivedAccept.set(exchange.getRequestHeaders().getFirst("Accept"));
            receivedBody.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            writeResponse(exchange, 200, "{\"outcome\":\"created\",\"count\":47}");
        });

        EchoResponse response = awaitSuccess(CLIENT.postJsonAsync(
                configForServer("secret-token", Duration.ofSeconds(5)),
                "/api/v1/issues",
                new EchoPayload("hello"),
                EchoResponse.class));

        assertEquals("created", response.outcome());
        assertEquals(47, response.count());
        assertEquals("POST", receivedMethod.get());
        assertEquals("secret-token", receivedToken.get());
        assertEquals("application/json; charset=utf-8", receivedContentType.get());
        assertEquals("application/json", receivedAccept.get());
        assertEquals("{\"message\":\"hello\"}", receivedBody.get());
    }

    @Test
    void postJsonAsyncOmitsTokenHeaderWhenTokenBlank() throws Exception {
        AtomicBoolean sawTokenHeader = new AtomicBoolean(true);

        startServer(exchange -> {
            sawTokenHeader.set(exchange.getRequestHeaders().containsKey(SidecarHttpClient.TOKEN_HEADER));
            writeResponse(exchange, 200, "{\"outcome\":\"ok\",\"count\":1}");
        });

        EchoResponse response = awaitSuccess(CLIENT.postJsonAsync(
                configForServer("   ", Duration.ofSeconds(5)),
                "/api/v1/issues",
                new EchoPayload("hello"),
                EchoResponse.class));

        assertEquals("ok", response.outcome());
        assertFalse(sawTokenHeader.get(), "Blank token must omit X-Sidecar-Token header");
    }

    @Test
    void postJsonAsyncExtractsFastApiErrorDetailOnNon2xx() throws Exception {
        startServer(exchange ->
                writeResponse(exchange, 503, "{\"detail\":\"Issue triage service is temporarily unavailable.\"}"));

        SidecarHttpException httpErr = awaitSidecarFailure(CLIENT.postJsonAsync(
                configForServer("secret-token", Duration.ofSeconds(5)),
                "/api/v1/issues",
                new EchoPayload("hello"),
                EchoResponse.class));

        assertEquals(503, httpErr.statusCode());
        assertEquals("Issue triage service is temporarily unavailable.", httpErr.detail());
    }

    @Test
    void postJsonAsyncRejectsMalformedJsonResponse() throws Exception {
        startServer(exchange -> writeResponse(exchange, 200, "not-valid-json"));

        SidecarHttpException httpErr = awaitSidecarFailure(CLIENT.postJsonAsync(
                configForServer("secret-token", Duration.ofSeconds(5)),
                "/api/v1/issues",
                new EchoPayload("hello"),
                EchoResponse.class));

        assertEquals(200, httpErr.statusCode());
        assertEquals("Sidecar returned malformed JSON.", httpErr.detail());
        assertInstanceOf(JsonParseException.class, httpErr.getCause());
    }

    @ParameterizedTest
    @ValueSource(strings = {"", "null"})
    void postJsonAsyncRejectsEmptyOrNullJsonResponseBody(String emptyBody) throws Exception {
        startServer(exchange -> writeResponse(exchange, 200, emptyBody));

        SidecarHttpException httpErr = awaitSidecarFailure(CLIENT.postJsonAsync(
                configForServer("secret-token", Duration.ofSeconds(5)),
                "/api/v1/issues",
                new EchoPayload("hello"),
                EchoResponse.class));

        assertEquals(200, httpErr.statusCode());
        assertEquals("Sidecar returned an empty JSON response.", httpErr.detail());
    }

    @Test
    void postJsonAsyncWrapsRequestTimeoutIntoSidecarHttpException() throws Exception {
        releaseHandler = new CountDownLatch(1);
        CountDownLatch handlerEntered = new CountDownLatch(1);
        startServer(exchange -> {
            handlerEntered.countDown();
            try {
                releaseHandler.await(5, TimeUnit.SECONDS);
            } catch (InterruptedException ignored) {
                Thread.currentThread().interrupt();
            }
        });

        SidecarHttpException httpErr = awaitSidecarFailure(CLIENT.postJsonAsync(
                configForServer("secret-token", Duration.ofMillis(150)),
                "/api/v1/issues",
                new EchoPayload("hello"),
                EchoResponse.class));

        assertTrue(handlerEntered.await(2, TimeUnit.SECONDS), "Expected request to reach local test server");
        assertEquals(SidecarHttpException.NO_HTTP_STATUS, httpErr.statusCode());
        assertInstanceOf(HttpTimeoutException.class, httpErr.getCause());
    }

    @Test
    void postJsonAsyncFailsGracefullyOnInvalidUrl() {
        SidecarConfig config = new SidecarConfig("http://bad host with spaces", "tok", Duration.ofSeconds(5));

        SidecarHttpException httpErr = awaitSidecarFailure(
                CLIENT.postJsonAsync(config, "/api/v1/issues", new EchoPayload("hello"), EchoResponse.class));

        assertEquals(SidecarHttpException.NO_HTTP_STATUS, httpErr.statusCode());
        assertEquals("Invalid sidecar URL.", httpErr.detail());
        assertInstanceOf(IllegalArgumentException.class, httpErr.getCause());
    }

    @Test
    void postJsonAsyncFailsFastWhenBaseUrlUnconfigured() {
        SidecarConfig config = new SidecarConfig("", "tok", Duration.ofSeconds(5));

        SidecarHttpException httpErr = awaitSidecarFailure(
                CLIENT.postJsonAsync(config, "/api/v1/issues", new EchoPayload("hello"), EchoResponse.class));

        assertEquals(SidecarHttpException.NO_HTTP_STATUS, httpErr.statusCode());
        assertEquals(SidecarConfig.ENV_SIDECAR_URL + " is not configured.", httpErr.detail());
    }

    @ParameterizedTest
    @MethodSource("errorDetailCases")
    void extractErrorDetailHandlesBlankPlainTextAndNonPrimitiveJsonDetail(String body, String expected) {
        assertEquals(expected, SidecarHttpClient.extractErrorDetail(body));
    }

    private static Stream<Arguments> errorDetailCases() {
        return Stream.of(
                Arguments.of(null, ""),
                Arguments.of("   ", ""),
                Arguments.of("  Bad Gateway  ", "Bad Gateway"),
                Arguments.of("{\"detail\":[{\"msg\":\"too short\"}]}", "{\"detail\":[{\"msg\":\"too short\"}]}"));
    }

    @Test
    void extractErrorDetailTruncatesLongNonJsonErrorBodies() {
        String hugeBody = "x".repeat(500);

        String detail = SidecarHttpClient.extractErrorDetail(hugeBody);

        assertEquals(300, detail.length());
    }

    private interface ExchangeHandler {
        void handle(HttpExchange exchange) throws IOException;
    }

    private void startServer(ExchangeHandler handler) throws IOException {
        this.server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        this.server.createContext("/api/v1/issues", exchange -> {
            try {
                handler.handle(exchange);
            } finally {
                exchange.close();
            }
        });
        this.server.start();
    }

    private SidecarConfig configForServer(String token, Duration timeout) {
        String baseUrl = "http://127.0.0.1:" + this.server.getAddress().getPort();
        return new SidecarConfig(baseUrl, token, timeout);
    }

    private static <T> T awaitSuccess(CompletableFuture<T> future) throws Exception {
        return future.get(5, TimeUnit.SECONDS);
    }

    private static SidecarHttpException awaitSidecarFailure(CompletableFuture<?> future) {
        ExecutionException err = assertThrows(ExecutionException.class, () -> future.get(5, TimeUnit.SECONDS));
        return assertInstanceOf(SidecarHttpException.class, err.getCause());
    }

    private static void writeResponse(HttpExchange exchange, int status, String body) throws IOException {
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().add("Content-Type", "application/json");
        exchange.sendResponseHeaders(status, bytes.length);
        try (OutputStream out = exchange.getResponseBody()) {
            out.write(bytes);
        }
    }
}
