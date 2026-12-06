package com.intelligentraji.issuereporter.command;

/**
 * Pure pre-flight validator for /issue report descriptions before calling mc-ai-sidecar.
 */
public final class IssueMessageValidator {
    private IssueMessageValidator() {
    }

    public record ValidationResult(boolean valid, String sanitizedMessage, String errorMessage) {
        public static ValidationResult ok(String sanitizedMessage) {
            return new ValidationResult(true, sanitizedMessage, "");
        }

        public static ValidationResult error(String errorMessage) {
            return new ValidationResult(false, "", errorMessage);
        }
    }

    public static ValidationResult validate(String rawMessage, int minLength, int maxLength) {
        String trimmed = rawMessage == null ? "" : rawMessage.trim();
        if (trimmed.length() < minLength) {
            return ValidationResult.error(
                    "Description is too short (minimum " + minLength + " characters). Try /issue help."
            );
        }
        if (trimmed.length() > maxLength) {
            return ValidationResult.error(
                    "Description is too long (maximum " + maxLength + " characters; yours is " + trimmed.length() + ")."
            );
        }
        return ValidationResult.ok(trimmed);
    }
}
