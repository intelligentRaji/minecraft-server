---
trigger: always_on
description: Mandatory on-demand loading of per-mod AGENTS.md rules and <slug>-config skills when working with mod configurations
---

# Minecraft Mod Configuration

- **Load Per-Mod Harness On Demand:** Antigravity does **not** auto-discover `AGENTS.md` or `.agents/skills/` inside `server/mods/<slug>/` subfolders when running from the repository root. Before inspecting, editing, or answering questions about a mod's configuration under `server/mods/<slug>/configs/`, activate **`minecraft-mod-harness-manager`** and read/follow the target mod's `server/mods/<slug>/AGENTS.md` and `server/mods/<slug>/.agents/skills/<slug>-config/SKILL.md` (avoid loading unrelated mods' harnesses).
- **Source of Truth (`server/mods/<slug>/configs/`):** Edit static mod configs in `server/mods/<slug>/configs/` (mounted into `mc-forge-local` at `/opt/mc-sync/mod_configs` and synced to `deploy/local/data/` on `make local-restart`, and baked into the `mc-server` Docker image for `prod` `mc-forge-server` startup)—never edit static configs directly in `deploy/local/data/config/`, `deploy/local/data/world/serverconfig/`, or anywhere inside `deploy/prod/data/`.
- **Dev-Only Static Config Gate (`local` First):** When a user requests a mod behavior or setting change on `prod`, first determine whether it requires changing a static mod config under `server/mods/<slug>/configs/` (loading the target mod's harness on demand) or can be achieved live (e.g., via LuckPerms, `gamerule`, or RCON mod commands):
  - **If it requires a static config change:** Tell the user it must be done in `local` (dev) first (because `prod` uses baked `mc-server:prod` images from `main`) and ask if they would like to proceed in `local`.
  - **If it can be done dynamically/live without static config edits:** Proceed on `prod` using the appropriate live skill (`minecraft-rcon`, `minecraft-permission-manager`, `minecraft-role-manager`).
