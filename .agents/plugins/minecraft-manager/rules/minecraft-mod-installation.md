---
trigger: always_on
description: Declarative invariants and constraints for Minecraft mod management
---

# Minecraft Mod Governance & Invariants

### Platform Precedence & Fallback
- **Dev-Only Mod Changes (`local` First):** Installing, upgrading, patching, or removing mods (`deploy/local/modpack/`, `modpack.lock.json`, `assets/mods/`) is a `local` (dev) workflow and cannot be done directly on `prod`. If the user asks to modify mods directly on `prod`, explain that `prod` enforces `MODSYNC_LOCKFILE_CHECK=strict` from `main` and ask whether they would like to do it in `local` (dev) first.
- **Modrinth First:** Always query and install from Modrinth (API or catalog) for Minecraft 1.20.1 Forge by default.
- **Explicit Consent for Alternatives:** If a mod is absent from Modrinth, the agent must obtain user approval before downloading from alternative sources (e.g. CurseForge, GitHub). The request must provide: mod name, reason for absence, source URL, version, and mod loader.

### Mod Placement & Isolation
- **`deploy/local/modpack/server-client/`** *(tracked in `modpack.lock.json` and staged in `assets/mods/server-client/`)*: Content mods affecting world state, blocks, items, mobs, or dimensions. Required on both server and client.
- **`deploy/local/modpack/server-only/`** *(tracked in `modpack.lock.json` and staged in `assets/mods/server-only/`)*: Headless server utilities, pre-generation, performance, and backups. Excluded from client distribution.
- **`deploy/local/modpack/client-only/`** *(tracked in `modpack.lock.json` and staged in `assets/mods/client-only/`)*: Visual, rendering, audio, and HUD enhancements. Prohibited from server deployment to prevent headless crashes.

### State Consistency & Health Verification
- **Zero Drift Across All Targets:** On `local`, `deploy/local/data/mods/`, `deploy/local/modpack/`, local `modsync-api`, `assets/mods/`, and `modpack.lock.json` (regenerated via `make local-lock` and re-checked via `make local-reload`) must remain synchronized. On `prod`, `deploy/prod/modpack/`, `deploy/prod/data/mods/`, the lockfile baked into `modsync-api:prod` (reconciled via `make prod-modpack` and applied via `cd deploy/prod && make update`), and optional Google Drive backup (`minecraft-server/mods/` via `sync_mods_drive.py --env prod`) must remain synchronized. Never hand-edit `deploy/prod/modpack/` or `deploy/prod/data/`.
- **Boot Validation:** Any modification affecting server mods requires verifying container logs (`make local-logs` on `local`, `cd deploy/prod && make logs` on `prod`) to confirm the server starts cleanly and reports ready state (`[DedicatedServer]: Done`) without dependency or runtime errors.
