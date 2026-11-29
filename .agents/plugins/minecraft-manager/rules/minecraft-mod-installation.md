---
trigger: always_on
description: Declarative invariants and constraints for Minecraft mod management
---

# Minecraft Mod Governance & Invariants

### Platform Precedence & Fallback
- **Modrinth First:** Always query and install from Modrinth (API or catalog) for Minecraft 1.20.1 Forge by default.
- **Explicit Consent for Alternatives:** If a mod is absent from Modrinth, the agent must obtain user approval before downloading from alternative sources (e.g. CurseForge, GitHub). The request must provide: mod name, reason for absence, source URL, version, and mod loader.

### Mod Placement & Isolation
- **`deploy/dev/modpack/server-client/`** *(and `deploy/prod/modpack/server-client/`)*: Content mods affecting world state, blocks, items, mobs, or dimensions. Required on both server and client.
- **`deploy/dev/modpack/server-only/`** *(and `deploy/prod/modpack/server-only/`)*: Headless server utilities, pre-generation, performance, and backups. Excluded from client distribution.
- **`deploy/dev/modpack/client-only/`** *(and `deploy/prod/modpack/client-only/`)*: Visual, rendering, audio, and HUD enhancements. Prohibited from server deployment to prevent headless crashes.

### State Consistency & Health Verification
- **Zero Drift Across All Targets:** On `dev`, `deploy/dev/data/mods/` and dev `modsync-api` must match `deploy/dev/modpack/`. On `prod`, `deploy/prod/modpack/`, `deploy/prod/data/mods/`, prod `modsync-api` (via `python3 -m ci sync-prod` / `make prod-update`), and the Google Drive backup (`minecraft-server/mods/` via `sync_mods_drive.py --env prod`) must remain synchronized. Never edit `deploy/prod/` directly.
- **Boot Validation:** Any modification affecting server mods requires verifying container logs (`make dev-logs` on `dev`, `make prod-logs` on `prod`) to confirm the server starts cleanly and reports ready state (`[DedicatedServer]: Done`) without dependency or runtime errors.
