package com.intelligentraji.issuereporter.command;

import com.intelligentraji.mccore.sidecar.SidecarHttpException;
import com.mojang.brigadier.CommandDispatcher;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.network.chat.Component;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import java.util.List;
import java.util.concurrent.CompletionException;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

class IssueCommandTest {
    @ParameterizedTest
    @ValueSource(strings = {"issue", "issue help", "issue bug", "issue idea"})
    void commandTreeRoutesHelpAndIncompleteSubcommandsToHelpHandler(String input) throws Exception {
        AtomicInteger helpCalls = new AtomicInteger();
        AtomicInteger reportCalls = new AtomicInteger();
        CommandDispatcher<CommandSourceStack> dispatcher = new CommandDispatcher<>();
        IssueCommand.register(
                dispatcher,
                (source, category, desc) -> reportCalls.incrementAndGet(),
                source -> helpCalls.incrementAndGet()
        );

        dispatcher.execute(input, null);

        assertEquals(1, helpCalls.get(), "Expected help handler invoked for: " + input);
        assertEquals(0, reportCalls.get(), "Report handler must not run for: " + input);
    }

    @Test
    void commandTreeRoutesBugSubcommandWithBugCategoryHint() throws Exception {
        AtomicReference<String> capturedCategory = new AtomicReference<>();
        AtomicReference<String> capturedDescription = new AtomicReference<>();
        CommandDispatcher<CommandSourceStack> dispatcher = new CommandDispatcher<>();
        IssueCommand.register(
                dispatcher,
                (source, category, desc) -> {
                    capturedCategory.set(category);
                    capturedDescription.set(desc);
                    return 1;
                },
                source -> 1
        );

        dispatcher.execute("issue bug waystone crashes in twilight forest", null);

        assertEquals(IssueCommand.CATEGORY_BUG, capturedCategory.get());
        assertEquals("waystone crashes in twilight forest", capturedDescription.get());
    }

    @Test
    void commandTreeRoutesIdeaSubcommandWithEnhancementCategoryHint() throws Exception {
        AtomicReference<String> capturedCategory = new AtomicReference<>();
        AtomicReference<String> capturedDescription = new AtomicReference<>();
        CommandDispatcher<CommandSourceStack> dispatcher = new CommandDispatcher<>();
        IssueCommand.register(
                dispatcher,
                (source, category, desc) -> {
                    capturedCategory.set(category);
                    capturedDescription.set(desc);
                    return 1;
                },
                source -> 1
        );

        dispatcher.execute("issue idea add a spawn teleport board", null);

        assertEquals(IssueCommand.CATEGORY_ENHANCEMENT, capturedCategory.get());
        assertEquals("add a spawn teleport board", capturedDescription.get());
    }

    @Test
    void commandTreeRoutesFreeformIssueWithNullCategoryHint() throws Exception {
        AtomicReference<String> capturedCategory = new AtomicReference<>("sentinel");
        AtomicReference<String> capturedDescription = new AtomicReference<>();
        CommandDispatcher<CommandSourceStack> dispatcher = new CommandDispatcher<>();
        IssueCommand.register(
                dispatcher,
                (source, category, desc) -> {
                    capturedCategory.set(category);
                    capturedDescription.set(desc);
                    return 1;
                },
                source -> 1
        );

        dispatcher.execute("issue waystone drops me underground", null);

        assertNull(capturedCategory.get());
        assertEquals("waystone drops me underground", capturedDescription.get());
    }

    @Test
    void commandTreeFallsBackToFreeformDescriptionWhenHelpHasExtraWords() throws Exception {
        AtomicReference<String> capturedCategory = new AtomicReference<>("sentinel");
        AtomicReference<String> capturedDescription = new AtomicReference<>();
        CommandDispatcher<CommandSourceStack> dispatcher = new CommandDispatcher<>();
        IssueCommand.register(
                dispatcher,
                (source, category, desc) -> {
                    capturedCategory.set(category);
                    capturedDescription.set(desc);
                    return 1;
                },
                source -> 0
        );

        dispatcher.execute("issue help me my base vanished after restart", null);

        assertNull(capturedCategory.get());
        assertEquals("help me my base vanished after restart", capturedDescription.get());
    }

    @Test
    void mapFailureToChatSurfaces422ValidationDetail() {
        List<Component> lines = IssueCommand.mapFailureToChat(
                "Wakaria",
                new CompletionException(new SidecarHttpException(422, "raw_message must be at least 10 characters."))
        );

        assertEquals(1, lines.size());
        assertTrue(lines.get(0).getString().contains("raw_message must be at least 10 characters."));
    }

    @Test
    void mapFailureToChatHidesInternal5xxDetailsBehindUnavailableMessage() {
        List<Component> lines = IssueCommand.mapFailureToChat(
                "Wakaria",
                new CompletionException(new SidecarHttpException(502, "internal upstream stack trace"))
        );

        assertEquals(1, lines.size());
        String rendered = lines.get(0).getString();
        assertTrue(rendered.contains("temporarily unavailable"));
        assertFalse(rendered.contains("internal upstream stack trace"));
    }
}
