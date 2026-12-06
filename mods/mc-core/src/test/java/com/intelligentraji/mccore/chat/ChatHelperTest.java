package com.intelligentraji.mccore.chat;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.ClickEvent;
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

    @Test
    void clickableLinkAttachesOpenUrlAndHoverEventsForHttpsUrl() {
        MutableComponent link = ChatHelper.clickableLink(
                "[Open on GitHub]",
                "https://github.com/intelligentRaji/minecraft-server/issues/47",
                "Open issue in browser");

        assertEquals("[Open on GitHub]", link.getString());
        assertTrue(link.getStyle().isUnderlined());
        ClickEvent clickEvent = link.getStyle().getClickEvent();
        assertNotNull(clickEvent);
        assertEquals(ClickEvent.Action.OPEN_URL, clickEvent.getAction());
        assertEquals("https://github.com/intelligentRaji/minecraft-server/issues/47", clickEvent.getValue());
        HoverEvent hoverEvent = link.getStyle().getHoverEvent();
        assertNotNull(hoverEvent);
        assertEquals(HoverEvent.Action.SHOW_TEXT, hoverEvent.getAction());
    }

    @ParameterizedTest
    @NullAndEmptySource
    @ValueSource(strings = {"   ", "javascript:alert(1)", "file:///etc/passwd", "ftp://example.com"})
    void clickableLinkOmitsClickEventForUnsafeUrls(String unsafeUrl) {
        MutableComponent link = ChatHelper.clickableLink("[Link]", unsafeUrl, "Hover");

        assertNull(link.getStyle().getClickEvent());
    }
}
