---
name: lint-check
description: Agent lint guide mapping file types to their corresponding linters, type checkers, and syntax validators. Use whenever running lint or verifying modified files.
---

# Lint & Static Check Reference

Run the checks matching every modified file type and resolve any reported errors or warnings.

| File Type | Check Command(s) | Notes |
| :--- | :--- | :--- |
| **Python (`*.py`, `*.spec`)** | `uv run --no-sync ruff check .` (or `uv run --no-sync ruff check <paths>` / `make lint`)<br>`uv run --no-sync pyright` (or `uv run --no-sync pyright <paths>`)<br>`python3 -m py_compile <paths>` (for standalone scripts or `.spec` files without tests) | Ruff checks lint, import order, and annotations (including `.spec`); Pyright performs static type and narrowing checks. |
| **Java (`mods/**/*.java`)** | `cd mods && ./gradlew spotlessCheck checkstyleMain checkstyleTest compileJava compileTestJava --no-daemon`<br>`docker run --rm --user $(id -u):$(id -g) -v "$(pwd)/mods:/workspace" -v mc-forge-gradle-cache:/home/gradle/.gradle -w /workspace gradle:8.8-jdk17 ./gradlew spotlessCheck checkstyleMain checkstyleTest compileJava compileTestJava --no-daemon` (when JDK 17 is not installed on host)<br>Auto-format: `./gradlew spotlessApply --no-daemon` (from `mods/` or via the same Docker command) | Spotless (`palantirJavaFormat`, unused imports, trailing whitespace, final newline), Checkstyle (`mods/config/checkstyle/checkstyle.xml`, `maxWarnings = 0`), and strict `javac` (`-Xlint:all -Xlint:-processing -Werror`), matching `.github/workflows/lint.yml`. Prefix tasks with `:<subproject>:` (e.g., `:mc-core:spotlessCheck`) to scope to a single mod. |
| **Docker Compose (`deploy/*/docker-compose.yml`)** | `docker compose -f deploy/local/docker-compose.yml --env-file deploy/local/.env.example config --quiet`<br>`docker compose -f deploy/prod/docker-compose.yml --env-file deploy/prod/.env.example config --quiet`<br>`docker compose -f deploy/wireguard/docker-compose.yml config --quiet` | Validates host-local compose syntax and variable interpolation when `deploy/` stacks exist on the machine. |
