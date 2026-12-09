# Technical Design Document: Global Multi-Mod Configuration & AI Harness Architecture

> **Companion To:**
> - [mod_harness_architecture.md](./mod_harness_architecture.md) *(Per-Mod Vertical Slice Specification)*
>
> **Scope:** Repository-wide configuration synchronization (`docker-compose.yml` $\rightarrow$ `sync_mod_configurations` $\rightarrow$ `server/mods/*/sync.py`), on-demand per-mod skill/rule loading (`minecraft-mod-configuration.md` + `minecraft-mod-harness-manager`), core plugin rules/skills (`.agents/plugins/minecraft-dev/` & `.agents/plugins/minecraft-ops/`), and onboarding via `minecraft-harness-factory` + global `agent-factory` (`architect`, `implementer`, `reviewer`).  
> **Status:** Implemented & Verified (v11)

---

## 1. Global Architectural Principles

1. **Container-Startup-Only Synchronization (`mc-forge-server`):**
   - Configuration placement from `mods/*/configs/` into `/data/` runs **automatically and exclusively** when the `mc-forge-server` Docker container starts (`python3 /sync_mod_configurations.py && exec /start`).
   - There is **no** manual `make config-push` / `config-pull` workflow, and **no** skill or `AGENTS.md` instructs agents to sync `data/` with the repo on config changes.
2. **One-Way Source of Truth (`mods/<slug>/configs/` $\rightarrow$ `data/`):**
   - Static configuration is edited only in `mods/<slug>/configs/`. Live runtime state (player UUIDs, world coordinates, databases) and secrets remain exclusively in `data/`.
   - Core `server.properties` keys are managed via environment variables in `deploy/local/docker-compose.yml` / `deploy/prod/docker-compose.yml` / `.env` (per [minecraft-server-operations.md](../../.agents/plugins/minecraft-ops/rules/minecraft-server-operations.md)).
3. **Decoupled Per-Mod Slices (`server/mods/*/`):**
   - Each onboarded mod owns its own independent vertical slice (`configs/`, `sync.py`, `test_sync.py`, `AGENTS.md`, and `.agents/skills/<slug>-config/SKILL.md`), defined in [mod_harness_architecture.md](./mod_harness_architecture.md).
4. **On-Demand Per-Mod Skill & Rule Loading (No Global `.agents/skills.json`):**
   - Antigravity launched from the repository root does not auto-discover `AGENTS.md` or `.agents/skills/` inside `server/mods/<slug>/` subfolders. Instead, the always-on rule [minecraft-mod-configuration.md](../../.agents/plugins/minecraft-dev/rules/minecraft-mod-configuration.md) and the `minecraft-mod-harness-manager` skill direct the agent to explicitly read and follow the target mod's `server/mods/<slug>/AGENTS.md` and `server/mods/<slug>/.agents/skills/<slug>-config/SKILL.md` on demand (without loading unrelated mods).

---

## 2. Global System Topology

```mermaid
flowchart TD
    subgraph ContainerBoot["1. Server Startup (mc-forge-server Container)"]
        Compose["docker-compose.yml\n(Mounts ./mods:ro & ./sync_mod_configurations.py:ro)"]
        Entrypoint["Entrypoint:\npython3 /sync_mod_configurations.py && exec /start"]
        RootSync["/sync_mod_configurations.py\n(Discovers & runs all /mods/*/sync.py; fail-fast)"]
        Compose --> Entrypoint --> RootSync
    end

    subgraph ModSlices["2. Per-Mod Vertical Slices (mods/*/)"]
        ModA["mods/paradigm/\n(configs/, sync.py, test_sync.py, AGENTS.md, .agents/skills/)"]
        ModB["mods/<mod-b>/\n(configs/, sync.py, test_sync.py, AGENTS.md, .agents/skills/)"]
        ModN["mods/<mod-n>/\n(...)"]
    end

    subgraph RuntimeVolume["3. Live Server Volume (/data/)"]
        DataDir["/data/config/ & /data/world/serverconfig/\n(Static configs placed, mixed files key-merged,\nsecrets & runtime state untouched)"]
    end

    subgraph GlobalAI["4. Global AI Platform (.agents/)"]
        ModConfigRule["rules/minecraft-mod-configuration.md\n(Requires on-demand loading of target mod harness)"]
        Plugin["minecraft-dev & minecraft-ops Plugins\n• rules/ (mod-installation, server-operations, mod-configuration)\n• skills/ (mod-manager, mod-harness-manager, harness-factory, rcon, roles, perms, gdrive)\n• Global agent-factory (architect, implementer, reviewer)"]
    end

    RootSync -->|"Executes in sorted order"| ModA
    RootSync -->|"Executes in sorted order"| ModB
    RootSync -->|"Executes in sorted order"| ModN

    ModA -->|"Atomic placement & merge"| DataDir
    ModB -->|"Atomic placement & merge"| DataDir
    ModN -->|"Atomic placement & merge"| DataDir

    ModConfigRule -.->|"Loads target AGENTS.md & SKILL.md on demand"| ModA
    ModConfigRule -.->|"Loads target AGENTS.md & SKILL.md on demand"| ModB
    Plugin -->|"Onboards / maintains / removes"| ModSlices
```

---

## 3. Global Repository Structure

```text
<repo-root>/
├── docker-compose.yml                           # Mounts ./mods & /sync_mod_configurations.py; runs sync on boot
├── sync_mod_configurations.py                   # Global runner executing all mods/*/sync.py (--dry-run, --mod)
├── test_sync_mod_configurations.py              # Global runner test suite (4 tests)
├── Makefile                                     # Server lifecycle targets (up, down, restart, logs, sync, backup)
├── .agents/
│   └── plugins/
│       └── minecraft-dev/
│           ├── plugin.json
│           ├── rules/
│           │   ├── minecraft-datapack-configuration.md
│           │   ├── minecraft-mod-configuration.md
│           │   └── minecraft-mod-installation.md
│           └── skills/
│               ├── minecraft-gdrive-sync/
│               ├── minecraft-harness-factory/
│               │   └── SKILL.md                 # Shared 6-stage onboarding workflow (global agent-factory)
│               ├── minecraft-mod-harness-manager/
│               │   ├── SKILL.md                 # Mod lifecycle runbook
│               │   ├── references/
│               │   │   └── mod-slice-spec.md    # Authoritative Layer 1 & Layer 2 mod spec
│               │   └── scripts/
│               │       └── remove_mod_harness.py
│               ├── minecraft-datapack-harness-manager/
│               └── minecraft-mod-manager/
├── mods/                                        # Per-mod vertical slices (see mod_harness_architecture.md)
│   └── paradigm/                                # Reference slice
├── modpack/                                     # Mod .jar binaries (gitignored, synced to Google Drive)
└── data/                                        # Live Docker runtime volume (gitignored)
```

---

## 4. Global Lifecycle: Install, Onboard, Maintain & Remove

### 4.1 Global Startup Runner (`/sync_mod_configurations.py`)
- Discovers all `mods/*/sync.py` scripts in sorted order (or a single slice with `--mod <slug>`).
- Executes each script with `sys.executable` and fails fast on the first non-zero exit code—preventing `mc-forge-server` from booting with broken invariants or leaked secrets.
- Verified inside `itzg/minecraft-server:latest` (which includes Python 3.12.3 and `/start` $\rightarrow$ `exec /image/scripts/start`).

### 4.2 Mod Onboarding & Removal Pipeline (`minecraft-mod-harness-manager` + `minecraft-harness-factory`)
1. **Install Mod (`minecraft-mod-manager`):** Downloads `.jar` into `deploy/local/modpack/`, syncs to `deploy/local/data/mods/`, and boots `mc-forge-local` so the mod generates its default configs in `deploy/local/data/`.
2. **Onboard Slice (`minecraft-harness-factory` + `references/mod-slice-spec.md`):**
   - Orchestrates the global `agent-factory` subagents (`architect`, `implementer`, `reviewer` + `review-comments` `P0`–`P3` triage; with direct sequential fallback if unavailable):
   - **Stage 1 (`architect`):** Researches `deploy/local/data/`, classifies files/keys into 3 tiers, and writes a proportional slice plan (`STATUS: PLAN_READY`).
   - **Stage 2 (`reviewer` — Plan Review Mode):** Audits the plan against `mod-slice-spec.md` (`P0`–`P3`).
   - **Stage 3 (`implementer` — Layer 1):** Builds `server/mods/<slug>/{configs/, sync.py, test_sync.py}` with self-explanatory invariant errors, atomic `os.replace()` + `os.chown()`, and isolated tests (zero Layer 2 edits).
   - **Stage 4 (`reviewer` — Layer 1 Audit):** Audits Layer 1 security, runtime-state isolation, configuration completeness against `deploy/local/data/`, unit tests, `--dry-run`, and idempotency.
   - **Stage 5 (`implementer` — Layer 2):** Authors `server/mods/<slug>/AGENTS.md` (at mod root) and `server/mods/<slug>/.agents/skills/<slug>-config/SKILL.md` (pure mod domain guide; zero Layer 1 edits).
   - **Stage 6 (`reviewer` — Layer 2 Audit):** Audits Layer 2 placement, zero scripts in `.agents/`, security/invariant coverage, and `SKILL.md` clarity/hygiene.
3. **Maintain Slice:** Whenever `server/mods/<slug>/configs/` changes structurally (new files, new runtime/static keys, new invariants), `server/mods/<slug>/sync.py` and `server/mods/<slug>/test_sync.py` are updated and verified together.
4. **Remove Slice:** `remove_mod_harness.py <slug>` deletes `server/mods/<slug>/`.
