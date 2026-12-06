package com.intelligentraji.mccore.sidecar;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.concurrent.CompletionException;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.Test;

class SidecarHttpClientTest {
    private record EchoPayload(String message) {}

    private record EchoResponse(String outcome, int count) {}

    @Test
    void postJsonAsyncSendsTokenHeaderAndParsesJsonResponse() throws Exception {
        AtomicReference<String> receivedToken = new AtomicReference<>();
        AtomicReference<String> receivedBody = new AtomicReference<>();
        AtomicReference<String> receivedContentType = new AtomicReference<>();

        HttpServer server = startServer(exchange -> {
            receivedToken.set(exchange.getRequestHeaders().getFirst(SidecarHttpClient.TOKEN_HEADER));
            receivedContentType.set(exchange.getRequestHeaders().getFirst("Content-Type"));
            receivedBody.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            writeResponse(exchange, 200, "{\"outcome\":\"created\",\"count\":47}");
        });
        try {
            SidecarConfig config = new SidecarConfig(baseUrl(server), "secret-token", Duration.ofSeconds(5));
            SidecarHttpClient client = new SidecarHttpClient();

            EchoResponse response = client.postJsonAsync(
                            config, "/api/v1/issues", new EchoPayload("hello"), EchoResponse.class)
                    .join();

            assertEquals("created", response.outcome());
            assertEquals(47, response.count());
            assertEquals("secret-token", receivedToken.get());
            assertEquals("{\"message\":\"hello\"}", receivedBody.get());
            assertTrue(receivedContentType.get().startsWith("application/json"));
        } finally {
            server.stop(0);
        }
    }

    @Test
    void postJsonAsyncExtractsFastApiErrorDetailOnNon2xx() throws Exception {
        HttpServer server = startServer(exchange ->
                writeResponse(exchange, 503, "{\"detail\":\"Issue triage service is temporarily unavailable.\"}"));
        try {
            SidecarConfig config = new SidecarConfig(baseUrl(server), "secret-token", Duration.ofSeconds(5));
            SidecarHttpClient client = new SidecarHttpClient();

            CompletionException err = assertThrows(CompletionException.class, () -> client.postJsonAsync(
                            config, "/api/v1/issues", new EchoPayload("hello"), EchoResponse.class)
                    .join());

            SidecarHttpException httpErr = assertInstanceOf(SidecarHttpException.class, err.getCause());
            assertEquals(503, httpErr.statusCode());
            assertEquals("Issue triage service is temporarily unavailable.", httpErr.detail());
        } finally {
            server.stop(0);
        }
    }

    @Test
    void postJsonAsyncRejectsMalformedJsonResponse() throws Exception {
        HttpServer server = startServer(exchange -> writeResponse(exchange, 200, "not-valid-json"));
        try {
            SidecarConfig config = new SidecarConfig(baseUrl(server), "secret-token", Duration.ofSeconds(5));
            SidecarHttpClient client = new SidecarHttpClient();

            CompletionException err = assertThrows(CompletionException.class, () -> client.postJsonAsync(
                            config, "/api/v1/issues", new EchoPayload("hello"), EchoResponse.class)
                    .join());

            SidecarHttpException httpErr = assertInstanceOf(SidecarHttpException.class, err.getCause());
            assertEquals(200, httpErr.statusCode());
            assertTrue(httpErr.detail().contains("malformed JSON"));
        } finally {
            server.stop(0);
        }
    }

    @Test
    void postJsonAsyncFailsGracefullyOnInvalidUrl() {
        SidecarConfig config = new SidecarConfig("http://bad host with spaces", "tok", Duration.ofSeconds(5));
        SidecarHttpClient client = new SidecarHttpClient();

        CompletionException err = assertThrows(CompletionException.class, () -> client.postJsonAsync(
                        config, "/api/v1/issues", new EchoPayload("hello"), EchoResponse.class)
                .join());

        SidecarHttpException httpErr = assertInstanceOf(SidecarHttpException.class, err.getCause());
        assertEquals(SidecarHttpException.NO_HTTP_STATUS, httpErr.statusCode());
    }

    @Test
    void postJsonAsyncFailsFastWhenBaseUrlUnconfigured() {
        SidecarConfig config = new SidecarConfig("", "tok", Duration.ofSeconds(5));
        SidecarHttpClient client = new SidecarHttpClient();

        CompletionException err = assertThrows(CompletionException.class, () -> client.postJsonAsync(
                        config, "/api/v1/issues", new EchoPayload("hello"), EchoResponse.class)
                .join());

        SidecarHttpException httpErr = assertInstanceOf(SidecarHttpException.class, err.getCause());
        assertEquals(SidecarHttpException.NO_HTTP_STATUS, httpErr.statusCode());
        assertTrue(httpErr.detail().contains(SidecarConfig.ENV_SIDECAR_URL));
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

    private static HttpServer startServer(ExchangeHandler handler) throws IOException {
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/api/v1/issues", handler::handle);
        server.start();
        return server;
    }

    private static String baseUrl(HttpServer server) {
        return "http://127.0.0.1:" + server.getAddress().getPort();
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
