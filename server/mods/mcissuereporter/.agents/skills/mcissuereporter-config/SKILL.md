---
name: mcissuereporter-config
description: Inspect and configure MC Issue Reporter server-only settings (sidecar HTTP timeout, coordinate privacy guardrail, and /issue description length bounds) in server/mods/mcissuereporter/configs/.
---

# MC Issue Reporter Configuration Guide (`mcissuereporter-config`)

Use this skill to inspect and modify **MC Issue Reporter** (`mc-issue-reporter-0.1.0.jar`, Forge `modId = mcissuereporter`, server-only, depends on `mccore`) configuration in `server/mods/mcissuereporter/configs/`. The mod provides the in-game `/issue` command backed by `mc-ai-sidecar` for duplicate-aware GitHub issue reporting.

> **Restart & Live Operations:** There is no `/issue reload` command. Changes to `server/mods/mcissuereporter/configs/mcissuereporter-common.toml` require restarting the server to take effect, and changes to the `AI_SIDECAR_URL` or `AI_SIDECAR_TOKEN` container environment variables require recreating the server container. Player access via the `issuereporter.use` permission node can be granted or denied live in LuckPerms without restarting.

---

## 1. Configuration Files Overview (`server/mods/mcissuereporter/configs/`)

| File | Purpose & Key Settings | Format |
| :--- | :--- | :--- |
| `mcissuereporter-common.toml` | Sidecar HTTP timeout (`[sidecar]`), `/issue` privacy/validation (`[reporting]`), and mod-side player rate limits (`[limits]`). | TOML |

---

## 2. `mcissuereporter-common.toml` Reference

Only the `[sidecar]`, `[reporting]`, and `[limits]` tables are permitted in `server/mods/mcissuereporter/configs/mcissuereporter-common.toml`.

### 2.1 `[sidecar]`
- `timeoutMs` (integer, range `1000..60000`, default `15000`): HTTP request timeout in milliseconds for async `POST {AI_SIDECAR_URL}/api/v1/issues` calls to `mc-ai-sidecar`. Must stay within `1000..60000` (matching `SidecarConfig` bounds in `mc-core`) so requests neither time out prematurely under LLM latency nor hang indefinitely.

### 2.2 `[reporting]`
- `includeCoordinates` (boolean, default `false`): Whether exact player block coordinates are attached to issue context alongside dimension, biome, held item, and health.
  - **Privacy Guardrail:** Defaults to `false` and should remain `false` for public GitHub repositories so player base coordinates are not exposed publicly.
- `minMessageLength` (integer, range `1..200`, default `10`): Minimum non-whitespace character length of a `/issue` description before calling `mc-ai-sidecar`.
- `maxMessageLength` (integer, range `50..2000`, default `500`): Maximum character length of a `/issue` description.

### 2.3 `[limits]`
Mod-side per-player rate limits enforced in `IssueCommand` before sending any HTTP request to `mc-ai-sidecar` (complementing the persistent SQLite/global caps configured via `.env` on `mc-ai-sidecar`):
- `cooldownSeconds` (integer, range `0..3600`, default `60`): Minimum wait in seconds between `/issue` submissions per player (`0` disables mod-side cooldown).
- `dailyRequestLimit` (integer, range `0..100`, default `10`): Maximum `/issue` submissions per player per rolling 24 hours (`0` disables mod-side daily cap).
- `blockConcurrentRequests` (boolean, default `true`): Rejects a second `/issue` from the same player while their previous async request is still in-flight.

---

## 3. Commands & Permissions Reference

### 3.1 `/issue` Commands
Issue submission requires an in-game player; `/issue` and `/issue help` also work from the server console.

| Command | Behavior |
| :--- | :--- |
| `/issue` or `/issue help` | Prints usage, active message length bounds, and whether coordinates are attached. |
| `/issue <description>` | Submits a report with no category hint. |
| `/issue bug <description>` | Submits a report with the `bug` category hint. |
| `/issue idea <description>` | Submits a report with the `enhancement` category hint. |
| `/issue help <description>` | Submits a report with description `"help " + <description>` and no category hint. |

### 3.2 Permission Node
- `issuereporter.use`: Forge `PermissionAPI` node bridged by LuckPerms, defaulting to `true` for all players. Grant or deny this node live via LuckPerms to control who can run `/issue` without restarting the server.

---

## 4. Mandatory Server Invariants

1. **Strict TOML Schema, Types & Ranges (`mcissuereporter-common.toml`):**
   - Only `[sidecar]`, `[reporting]`, and `[limits]` tables are permitted, and none may contain unexpected keys.
   - `timeoutMs` must be an integer within `1000..60000`.
   - `includeCoordinates` must be a TOML boolean (`true` or `false`).
   - `minMessageLength` must be an integer within `1..200`.
   - `maxMessageLength` must be an integer within `50..2000`.
   - `cooldownSeconds` must be an integer within `0..3600`.
   - `dailyRequestLimit` must be an integer within `0..100`.
   - `blockConcurrentRequests` must be a TOML boolean (`true` or `false`).
2. **Cross-Field Length Invariant:**
   - `minMessageLength <= maxMessageLength` **must** hold (otherwise every `/issue` description is rejected).
3. **Public-Repo Privacy Guardrail:**
   - Keep `includeCoordinates = false` for public GitHub repositories so player base coordinates are not published in GitHub issues.
4. **Secrets & Environment Variable Exclusion:**
   - `AI_SIDECAR_URL` and `AI_SIDECAR_TOKEN` (provided to the mod via container environment variables) and sidecar-side credentials (`GITHUB_TOKEN`, `GEMINI_API_KEY`) must **never** be added to `mcissuereporter-common.toml` or committed as files inside `server/mods/mcissuereporter/configs/`.
   - Neither `[sidecar]` nor `[reporting]` may contain credential or URL keys (`token`, `sidecarToken`, `ai_sidecar_token`, `sidecarUrl`, `ai_sidecar_url`, `bearerToken`, `githubToken`, `authToken`, `geminiApiKey`, `apiKey`, `webhookUrl`, `password`, `secret`).
5. **Excluded Files & Artifacts:**
   - Never place secret files (`.env`, `.env.local`, `.env.prod`, `secrets.toml`, `secrets.json`), runtime/server directories (`logs/`, `world/`, `mods/`), symlinks, or runtime/archive/binary artifacts (`*.jar`, `*.db`, `*.sqlite`, `*.log`, `*.gz`, `*.zip`, `*.tar`, `*.tgz`, `*.bak`, `*.tmp`, `*.lock`) inside `server/mods/mcissuereporter/configs/`.
