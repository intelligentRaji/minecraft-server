---
name: java-testing
description: >-
  Project-scoped JUnit 5 (Jupiter) unit testing standards and conventions for
  Java mods under mods/. Use whenever writing, refactoring, or reviewing Java
  unit tests under mods/.
---

# Java Unit Testing Guide (`mods/`)

Project-specific JUnit 5 (Jupiter) conventions for Java unit tests under `mods/`.

## 1. `@BeforeEach` Setup Discipline

- **Use `@BeforeEach`** when multiple tests in a class share identical stateful setup (for example, creating a fresh Brigadier `CommandDispatcher` and registering the command under test, or initializing shared mutable test doubles).
- **Skip `@BeforeEach`** when:
  - Tests target pure/stateless functions where inline inputs keep each test self-contained and easier to read.
  - A resource (such as a local `HttpServer`) is only needed by a subset of tests or varies per test—use an opt-in helper method in the test and clean it up in `@AfterEach`.

## 2. Parameterized Tests: `@MethodSource` vs. `@CsvSource`

- **Prefer `@MethodSource`** (returning `Stream<Arguments>`) whenever test inputs contain:
  - `null` values, whitespace-only strings, punctuation, JSON, or long sentences.
  - Anything that would require custom delimiters (`delimiter = '|'`), `nullValues`, or awkward quoting in `@CsvSource`.
  - Real Java literals (`Arguments.of(...)`) keep test cases readable, compile-time type-checked, and easy to format.
- **Reserve `@CsvSource`** strictly for tiny, clean, immediately readable rows (for example, simple numeric pairs like `@CsvSource({"500, 1000", "15000, 15000", "120000, 60000"})`).

## 3. `@MethodSource` Provider Placement

- **Single-use providers:** Place the `private static Stream<Arguments>` method **directly below** the `@ParameterizedTest` method that references it (step-down readability—test first, data immediately underneath).
- **Shared providers:** If a provider is reused by multiple `@ParameterizedTest` methods in the same class, group it at the **bottom** of the test class.
- **Never at the top:** Do not place provider methods above `@Test` / `@ParameterizedTest` methods.
- **Enforcement:** Checkstyle does not have a built-in rule for `@MethodSource` provider placement, so enforce this by convention during writing and code review.

## 4. Synthetic Test Data Only

- **Never use real user information** (real player nicknames, GitHub handles, emails, UUIDs, tokens, or personal data) as mocked/fixture data in tests.
- Always use clearly synthetic placeholders (for example, `"TestPlayer"`, `00000000-0000-0000-0000-000000000001`, `"example-token"`).
