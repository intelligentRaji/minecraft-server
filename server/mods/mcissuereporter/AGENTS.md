# MC Issue Reporter — Configuration Rules (`server/mods/mcissuereporter/`)

## 1. Configuration Scope (`server/mods/mcissuereporter/configs/`)
- Edit MC Issue Reporter configuration directly inside `server/mods/mcissuereporter/configs/` (`mcissuereporter-common.toml`).
- For schema details, command/permission references, and invariants, activate the [`mcissuereporter-config` skill](file:///home/wakaria/dev/minecraft-server/server/mods/mcissuereporter/.agents/skills/mcissuereporter-config/SKILL.md).

## 2. Server Invariants
1. **Strict TOML Schema, Types & Ranges (`mcissuereporter-common.toml`):**
   - Only the `[sidecar]`, `[reporting]`, and `[limits]` tables are allowed; none may contain unexpected keys.
   - `[sidecar].timeoutMs`: integer in `1000..60000` (milliseconds, default `15000`).
   - `[reporting].includeCoordinates`: boolean (default `false`).
   - `[reporting].minMessageLength`: integer in `1..200` (default `10`).
   - `[reporting].maxMessageLength`: integer in `50..2000` (default `500`).
   - `[limits].cooldownSeconds`: integer in `0..3600` (seconds, default `60`; `0` disables mod-side cooldown).
   - `[limits].dailyRequestLimit`: integer in `0..100` (requests per 24h, default `10`; `0` disables mod-side daily cap).
   - `[limits].blockConcurrentRequests`: boolean (default `true`).
2. **Cross-Field Length Invariant:**
   - `minMessageLength <= maxMessageLength` **must** always hold; otherwise every `/issue` description is rejected.
3. **Public-Repo Privacy Guardrail:**
   - `includeCoordinates` defaults to `false` and should remain `false` for public GitHub repositories so player base coordinates are not exposed publicly.
4. **Live Permissions vs. Restart Behavior:**
   - Manage player access to `/issue` live via the `issuereporter.use` Forge permission node in LuckPerms (defaults to `true` for all players) without restarting the server.
   - There is no `/issue reload` command; changes to `server/mods/mcissuereporter/configs/mcissuereporter-common.toml` require restarting the server, and changes to `AI_SIDECAR_URL` or `AI_SIDECAR_TOKEN` require recreating the server container.

## 3. Secrets & Excluded Files
- Never add `AI_SIDECAR_URL`, `AI_SIDECAR_TOKEN`, `GITHUB_TOKEN`, `GEMINI_API_KEY`, or any credential/URL keys (`token`, `sidecarToken`, `ai_sidecar_token`, `sidecarUrl`, `ai_sidecar_url`, `bearerToken`, `githubToken`, `authToken`, `geminiApiKey`, `apiKey`, `webhookUrl`, `password`, `secret`) to `server/mods/mcissuereporter/configs/mcissuereporter-common.toml`.
- Never place secret files (`.env`, `.env.local`, `.env.prod`, `secrets.toml`, `secrets.json`), runtime/server directories (`logs/`, `world/`, `mods/`), symlinks, or runtime/archive/binary artifacts (`*.jar`, `*.db`, `*.sqlite`, `*.log`, `*.gz`, `*.zip`, `*.tar`, `*.tgz`, `*.bak`, `*.tmp`, `*.lock`) inside `server/mods/mcissuereporter/configs/`.
