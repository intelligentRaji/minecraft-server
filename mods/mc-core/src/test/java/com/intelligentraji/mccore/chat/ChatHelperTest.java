package com.intelligentraji.mccore.chat;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.ClickEvent;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.HoverEvent;
import net.minecraft.network.chat.MutableComponent;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullAndEmptySource;
import org.junit.jupiter.params.provider.ValueSource;

class ChatHelperTest {
    @Test
    void prefixFormatsBracketedLabelWithColor() {
        MutableComponent prefix = ChatHelper.prefix("IssueReporter", ChatFormatting.GOLD);

        assertEquals("[IssueReporter] ", prefix.getString());
        assertNotNull(prefix.getStyle().getColor());
        assertEquals(
                ChatFormatting.GOLD.getColor(), prefix.getStyle().getColor().getValue());
    }

    @ParameterizedTest
    @ValueSource(
            strings = {
                "https://github.com/intelligentRaji/minecraft-server/issues/47",
                "http://localhost:8000/issues/1",
                "HTTPS://GITHUB.COM/org/repo/issues/1",
                "  Http://example.com/issue  "
            })
    void isSafeHttpUrlAcceptsHttpAndHttpsIgnoringCaseAndPadding(String url) {
        assertTrue(ChatHelper.isSafeHttpUrl(url), "Expected safe HTTP(S) URL: " + url);
    }

    @Test
    void clickableLinkAttachesTrimmedOpenUrlAndHoverTextForHttpsUrl() {
        MutableComponent link = ChatHelper.clickableLink(
                "[Open on GitHub]",
                "  https://github.com/intelligentRaji/minecraft-server/issues/47  ",
                "Open issue in browser");

        assertEquals("[Open on GitHub]", link.getString());
        assertNotNull(link.getStyle().getColor());
        assertEquals(ChatFormatting.AQUA.getColor(), link.getStyle().getColor().getValue());
        assertTrue(link.getStyle().isUnderlined());
        ClickEvent clickEvent = link.getStyle().getClickEvent();
        assertNotNull(clickEvent);
        assertEquals(ClickEvent.Action.OPEN_URL, clickEvent.getAction());
        assertEquals("https://github.com/intelligentRaji/minecraft-server/issues/47", clickEvent.getValue());

        HoverEvent hoverEvent = link.getStyle().getHoverEvent();
        assertNotNull(hoverEvent);
        assertEquals(HoverEvent.Action.SHOW_TEXT, hoverEvent.getAction());
        Component hoverText = hoverEvent.getValue(HoverEvent.Action.SHOW_TEXT);
        assertNotNull(hoverText);
        assertEquals("Open issue in browser", hoverText.getString());
        assertNotNull(hoverText.getStyle().getColor());
        assertEquals(
                ChatFormatting.GRAY.getColor(), hoverText.getStyle().getColor().getValue());
    }

    @ParameterizedTest
    @NullAndEmptySource
    @ValueSource(strings = {"   "})
    void clickableLinkOmitsHoverEventWhenHoverTextNullOrBlank(String blankHover) {
        MutableComponent link = ChatHelper.clickableLink("[View]", "https://example.com/1", blankHover);

        assertNotNull(link.getStyle().getClickEvent());
        assertNull(link.getStyle().getHoverEvent());
    }

    @ParameterizedTest
    @NullAndEmptySource
    @ValueSource(strings = {"   ", "javascript:alert(1)", "file:///etc/passwd", "ftp://example.com"})
    void clickableLinkOmitsEventsAndUnderlineForUnsafeUrls(String unsafeUrl) {
        MutableComponent link = ChatHelper.clickableLink("[Link]", unsafeUrl, "Hover");

        assertEquals("[Link]", link.getString());
        assertNull(link.getStyle().getClickEvent(), "Unsafe URL must not attach ClickEvent: " + unsafeUrl);
        assertNull(link.getStyle().getHoverEvent(), "Unsafe URL must not attach HoverEvent: " + unsafeUrl);
        assertFalse(link.getStyle().isUnderlined(), "Unsafe URL must not be underlined: " + unsafeUrl);
        assertNotNull(link.getStyle().getColor());
        assertEquals(ChatFormatting.AQUA.getColor(), link.getStyle().getColor().getValue());
    }
}
