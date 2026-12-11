---
name: python-testing
description: >-
  Python unit testing conventions: test folders mirror the source folders, plus
  how to write fixtures, test doubles, parametrized cases, and assertions. Use
  whenever writing, moving, refactoring, or reviewing Python unit tests.
---

# Python Unit Testing Guide

Use the test framework the project already uses (pytest or unittest).

## 1. Mirror the Source Layout

A test file sits at the same relative path under `tests/` as the module it covers, with a `test_` prefix:

```text
src/<package>/auth.py              ->  tests/test_auth.py
src/<package>/users/service.py     ->  tests/users/test_service.py
src/<package>/routes/v1/auth.py    ->  tests/routes/v1/test_auth.py
```

- **One test file per source module.** When a module moves or is renamed, move its tests with it.
- **Recreate the subfolders** under `tests/`, with an `__init__.py` in each so that same-named files do not clash.

## 2. Test Cases

- **One behavior per test,** named after it: `test_expired_token_is_rejected`, not `test_auth_2`.
- **Variations:** use `pytest.mark.parametrize` or `self.subTest` instead of loops or copy-pasted tests.
- **Expected errors:** check the type and the message with `pytest.raises(..., match=...)` or `self.assertRaisesRegex`.
- **Assert observable results** (return values, files, output), not which internal functions were called.
- **Use made-up test data,** never real names, emails, or tokens.

## 3. Fixtures

- Put a shared fixture in the `conftest.py` of the lowest folder that covers every test using it. Keep fixtures and fakes used by one module in its test file.
- Clean up with `yield` fixtures or `self.addCleanup`, so teardown runs even when a test fails.
- Use `autouse` only for isolation that every test needs.
- When tests need the same object with different values, return a factory from the fixture.

## 4. Isolation

- Never touch real user files, the network, or a running service.
- Write files under `tmp_path` or `tempfile.TemporaryDirectory`.
- Change environment variables and globals with `monkeypatch` or `self.addCleanup`, so they are restored.
- Wait for threads with a `threading.Event` and a timeout, not `time.sleep()`.

## 5. Test Doubles

- **Pass the dependency in** (HTTP client, clock, path) and give the test a small fake.
- **Patch only when you cannot pass it in,** using `monkeypatch`.
- **Prefer fakes to `MagicMock`,** which accepts any call and can hide a broken one.
- For `httpx`, use `httpx.MockTransport`.
