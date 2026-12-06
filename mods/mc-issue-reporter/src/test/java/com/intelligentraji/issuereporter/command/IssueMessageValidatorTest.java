package com.intelligentraji.issuereporter.command;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullAndEmptySource;
import org.junit.jupiter.params.provider.ValueSource;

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
    @ValueSource(ints = {10, 500})
    void validateAcceptsExactMinAndMaxLengthBoundariesAfterTrimming(int exactLength) {
        String expected = "a".repeat(exactLength);
        String padded = "  " + expected + "  ";

        IssueMessageValidator.ValidationResult result = IssueMessageValidator.validate(padded, 10, 500);

        assertTrue(result.valid(), "Expected exact boundary length " + exactLength + " to be valid");
        assertEquals(expected, result.sanitizedMessage());
        assertEquals("", result.errorMessage());
    }

    @ParameterizedTest
    @NullAndEmptySource
    @ValueSource(strings = {"   ", "too short", "   123456789   "})
    void validateRejectsShortOrBlankDescriptions(String badInput) {
        IssueMessageValidator.ValidationResult result = IssueMessageValidator.validate(badInput, 10, 500);

        assertFalse(result.valid());
        assertEquals("", result.sanitizedMessage());
        assertEquals("Description is too short (minimum 10 characters). Try /issue help.", result.errorMessage());
    }

    @Test
    void validateRejectsDescriptionsExceedingMaxLength() {
        String tooLong = "a".repeat(501);

        IssueMessageValidator.ValidationResult result = IssueMessageValidator.validate(tooLong, 10, 500);

        assertFalse(result.valid());
        assertEquals("", result.sanitizedMessage());
        assertEquals("Description is too long (maximum 500 characters; yours is 501).", result.errorMessage());
    }
}
