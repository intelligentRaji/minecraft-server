package com.intelligentraji.issuereporter.command;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullAndEmptySource;
import org.junit.jupiter.params.provider.ValueSource;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class IssueMessageValidatorTest {
    @Test
    void validateAcceptsAndTrimsValidDescription() {
        IssueMessageValidator.ValidationResult result =
                IssueMessageValidator.validate("  waystone teleports me underground  ", 10, 500);

        assertTrue(result.valid());
        assertEquals("waystone teleports me underground", result.sanitizedMessage());
        assertEquals("", result.errorMessage());
    }

    @ParameterizedTest
    @NullAndEmptySource
    @ValueSource(strings = {"   ", "too short", "   123456789   "})
    void validateRejectsShortOrBlankDescriptions(String badInput) {
        IssueMessageValidator.ValidationResult result = IssueMessageValidator.validate(badInput, 10, 500);

        assertFalse(result.valid());
        assertTrue(result.errorMessage().contains("minimum 10"));
    }

    @Test
    void validateRejectsDescriptionsExceedingMaxLength() {
        String tooLong = "a".repeat(501);

        IssueMessageValidator.ValidationResult result = IssueMessageValidator.validate(tooLong, 10, 500);

        assertFalse(result.valid());
        assertTrue(result.errorMessage().contains("maximum 500"));
    }
}
