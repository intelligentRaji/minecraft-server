---
name: e2e-testing
description: >-
  End-to-end testing conventions for tests that run a real built application
  (binary, installer, or container image). Use whenever writing, refactoring,
  debugging, or reviewing E2E tests or their harnesses, or adding a new E2E
  suite.
---

# End-to-End Testing Guide

## 1. Layout

- **Name test files after user flows** (sign-up, checkout, update), not after source modules.
- **Separate intent from mechanics.** Tests say what should happen; a harness handles processes, containers, windows, and requests.

## 2. The System Under Test

- **Test the real build,** as a user would run it.
- **Build it once per run,** and allow pointing the suite at an already built one with an environment variable.

## 3. Isolation

- **Fake outside services locally.** Never call real third-party APIs, and never touch production.
- **Protect the host.** Run with a temporary home and config directory, or in a throwaway container.
- **Make host-changing tests opt-in** with an explicit flag, such as for tests that run an installer.

## 4. Reliability

- **Wait on a condition with a time limit** (a health check, a file, a window), never a fixed delay.
- **Clean up even when a test fails.** Register teardown as soon as a process or container starts, and kill child processes too.
- **Make failures readable.** Put exit codes, output, and logs in the error message.
- **Do not skip silently.** A missing prerequisite fails in CI, and may skip on a developer machine.
