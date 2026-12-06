package com.intelligentraji.issuereporter.command;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

import com.intelligentraji.issuereporter.chat.IssueChatRenderer;
import com.intelligentraji.mccore.sidecar.SidecarHttpException;
import com.mojang.brigadier.CommandDispatcher;
import java.util.List;
import java.util.concurrent.CompletionException;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.network.chat.Component;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

class IssueCommandTest {
    private CommandDispatcher<CommandSourceStack> dispatcher;
    private AtomicInteger helpCalls;
    private AtomicInteger reportCalls;
    private AtomicReference<String> capturedCategory;
    private AtomicReference<String> capturedDescription;

    @BeforeEach
    void setUpDispatcher() {
        dispatcher = new CommandDispatcher<>();
        helpCalls = new AtomicInteger();
        reportCalls = new AtomicInteger();
        capturedCategory = new AtomicReference<>();
        capturedDescription = new AtomicReference<>();
        IssueCommand.register(
                dispatcher,
                (source, category, desc) -> {
                    capturedCategory.set(category);
                    capturedDescription.set(desc);
                    return reportCalls.incrementAndGet();
                },
                source -> helpCalls.incrementAndGet());
    }

    @ParameterizedTest
    @ValueSource(strings = {"issue", "issue help", "issue bug", "issue idea"})
    void commandTreeRoutesHelpAndIncompleteSubcommandsToHelpHandler(String input) throws Exception {
        int result = dispatcher.execute(input, null);

        assertEquals(1, result);
        assertEquals(1, helpCalls.get(), "Expected help handler invoked for: " + input);
        assertEquals(0, reportCalls.get(), "Report handler must not run for: " + input);
    }

    @Test
    void commandTreeRoutesBugSubcommandWithBugCategoryHint() throws Exception {
        int result = dispatcher.execute("issue bug waystone crashes in twilight forest", null);

        assertEquals(1, result);
        assertEquals(1, reportCalls.get());
        assertEquals(0, helpCalls.get());
        assertEquals(IssueCommand.CATEGORY_BUG, capturedCategory.get());
        assertEquals("waystone crashes in twilight forest", capturedDescription.get());
    }

    @Test
    void commandTreeRoutesIdeaSubcommandWithEnhancementCategoryHint() throws Exception {
        int result = dispatcher.execute("issue idea add a spawn teleport board", null);

        assertEquals(1, result);
        assertEquals(1, reportCalls.get());
        assertEquals(0, helpCalls.get());
        assertEquals(IssueCommand.CATEGORY_ENHANCEMENT, capturedCategory.get());
        assertEquals("add a spawn teleport board", capturedDescription.get());
    }

    @Test
    void commandTreeRoutesFreeformIssueWithNullCategoryHint() throws Exception {
        int result = dispatcher.execute("issue waystone drops me underground", null);

        assertEquals(1, result);
        assertEquals(1, reportCalls.get());
        assertEquals(0, helpCalls.get());
        assertNull(capturedCategory.get());
        assertEquals("waystone drops me underground", capturedDescription.get());
    }

    @Test
    void commandTreeFallsBackToFreeformDescriptionWhenHelpHasExtraWords() throws Exception {
        int result = dispatcher.execute("issue help me my base vanished after restart", null);

        assertEquals(1, result);
        assertEquals(1, reportCalls.get());
        assertEquals(0, helpCalls.get());
        assertNull(capturedCategory.get());
        assertEquals("help me my base vanished after restart", capturedDescription.get());
    }

    @Test
    void mapFailureToChatSurfacesWrapped422ValidationDetail() {
        String detail = "raw_message must be at least 10 characters.";
        List<Component> lines = IssueCommand.mapFailureToChat(
                "TestPlayer", new CompletionException(new SidecarHttpException(422, detail)));

        assertEquals(1, lines.size());
        assertEquals(
                IssueChatRenderer.validationError(detail).getString(),
                lines.get(0).getString());
    }

    @Test
    void mapFailureToChatPreservesDirectSidecarExceptionWithUnderlyingCause() {
        String detail = "Invalid payload structure.";
        SidecarHttpException directError = new SidecarHttpException(422, detail, new IllegalArgumentException("bad"));

        List<Component> lines = IssueCommand.mapFailureToChat("TestPlayer", directError);

        assertEquals(1, lines.size());
        assertEquals(
                IssueChatRenderer.validationError(detail).getString(),
                lines.get(0).getString());
    }

    @Test
    void mapFailureToChatFallsBackToUnavailableWhen422DetailBlank() {
        List<Component> lines = IssueCommand.mapFailureToChat(
                "TestPlayer", new CompletionException(new SidecarHttpException(422, "   ")));

        assertEquals(1, lines.size());
        assertEquals(
                IssueChatRenderer.serviceUnavailable().getString(), lines.get(0).getString());
    }

    @ParameterizedTest
    @ValueSource(ints = {502, 503, SidecarHttpException.NO_HTTP_STATUS})
    void mapFailureToChatHidesNonValidationSidecarDetailsBehindUnavailableMessage(int statusCode) {
        List<Component> lines = IssueCommand.mapFailureToChat(
                "TestPlayer",
                new CompletionException(new SidecarHttpException(statusCode, "internal upstream stack trace")));

        assertEquals(1, lines.size());
        assertEquals(
                IssueChatRenderer.serviceUnavailable().getString(), lines.get(0).getString());
    }

    @Test
    void mapFailureToChatHandlesUnexpectedNonSidecarException() {
        List<Component> lines = IssueCommand.mapFailureToChat("TestPlayer", new RuntimeException("boom"));

        assertEquals(1, lines.size());
        assertEquals(
                IssueChatRenderer.serviceUnavailable().getString(), lines.get(0).getString());
    }
}
