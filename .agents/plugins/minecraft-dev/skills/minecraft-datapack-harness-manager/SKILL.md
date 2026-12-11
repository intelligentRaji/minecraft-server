---
name: minecraft-datapack-harness-manager
description: >-
  Configure onboarded datapacks under server/datapacks/<slug>/ by loading per-datapack
  AGENTS.md and <slug>-datapack/SKILL.md on demand, and create, maintain, audit,
  and remove per-datapack vertical slices under server/datapacks/<slug>/ — combining a
  Pydantic v2 Datapack Bridge (manifest.toml, config.toml or pack/, schema.py, sync.py,
  test_sync.py) with an AI Harness (server/datapacks/<slug>/AGENTS.md and
  server/datapacks/<slug>/.agents/skills/<slug>-datapack/SKILL.md).
---

# Minecraft Datapack Bridge & AI Harness Lifecycle Runbook

Lifecycle runbook for configuring onboarded datapacks on demand and onboarding, maintaining, or removing per-datapack slices under `server/datapacks/<slug>/`.

> **Dev-Only Static Datapack Gate:** Managed datapacks in `server/datapacks/<slug>/` are mounted live only on `local` and baked into `mc-server:prod` from `main`. When a user requests a datapack change on `prod`, tell them it must be developed and validated in `local` (dev) first and ask whether to proceed there.

---

### Step 1: Configure an Onboarded Datapack
Before reading, editing, or answering questions about an onboarded datapack under `server/datapacks/<slug>/`:

1. Read and follow the target datapack's (avoiding unrelated datapacks' harnesses):
   - `server/datapacks/<slug>/AGENTS.md` *(rules, Pydantic invariants, reload/restart scope, excluded files)*
   - `server/datapacks/<slug>/.agents/skills/<slug>-datapack/SKILL.md` *(domain schemas, tuning trade-offs, Minecraft 1.20.1 mechanics)*
2. Edit declarative configs in `server/datapacks/<slug>/` (`manifest.toml` + `config.toml` for Mode B `compiled` packs, or `pack/` for Mode A `static` packs). Never edit managed datapacks directly inside `deploy/local/data/world/datapacks/` or `deploy/prod/data/world/datapacks/`. If the change alters a Pydantic model or invariant in `schema.py` / `sync.py`, also follow **Step 3**.
3. Run `uv --directory server run --no-sync python -m unittest datapacks/<slug>/test_sync.py -v` and `uv --directory server run --no-sync python datapacks/<slug>/sync.py --dry-run`. Validate on `local` with `make local-restart` (`mc-forge-local` mounts `server/datapacks/` live at `/opt/mc-sync/datapacks` and runs `python3 -m sync_datapacks` on startup), verify `/datapack list enabled` via `minecraft-rcon --env local`, and inform the user that a `prod` image rollout (merge to `main` so `mc-server:prod` rebuilds, then `cd deploy/prod && make update`) is required for `mc-forge-server`.

---

### Step 2: Onboard a Datapack (Build Layer 1 Pydantic Bridge + Layer 2 AI Harness)
1. **Default to Mode A (`static`)** — store raw Minecraft `pack/pack.mcmeta` + `pack/data/<ns>/**/*.json` files directly in Git and validate them with Pydantic v2 models in `schema.py` (no Python JSON-builder code). Use **Mode B (`compiled`)** (`config.toml` compiled to Minecraft JSON) **only** when explicitly requested by the user or when generating many repetitive JSON files from one shared template (e.g., dozens of cross-mod recipes or bulk loot-table overrides).
2. Activate **`minecraft-harness-factory`** (`slice_type = "datapack"`) and pass [references/datapack-slice-spec.md](references/datapack-slice-spec.md) as the authoritative contract for the global `agent-factory` pipeline (`architect` → `reviewer` [Plan Review] → `implementer` [Layer 1 Bridge] → `reviewer` [Layer 1 Audit] → `implementer` [Layer 2 AI Harness] → `reviewer` [Layer 2 Audit]).

---

### Step 3: Maintain `schema.py`, `sync.py` & `test_sync.py` When a Datapack Evolves
Whenever a datapack's schema, knobs, rendered files, or invariants evolve:
- **Pydantic v2 schema updates (`schema.py`):** Keep `ConfigDict(extra="forbid", strict=True)`, `pack_format == 15`, strict lowercase `ResourceLocation` / `data/` paths, and self-explanatory `ValueError` messages explaining *why* each invariant exists.
- **Dependency & reload metadata (`manifest.toml`):** Keep `required_mods` accurate (lowercase Forge mod IDs, excluding `"minecraft"`) and `reload_scope` truthful (`"reload"`, `"restart"`, or `"restart_new_chunks"`).
- **Tests (`test_sync.py`):** Update and run `uv --directory server run --no-sync python -m unittest datapacks/<slug>/test_sync.py -v`, `uv --directory server run --no-sync python datapacks/<slug>/sync.py --dry-run`, `uv run --no-sync ruff check .`, and `uv run --no-sync pyright`.

---

### Step 4: Remove a Datapack Folder & AI Harness
When retiring a managed datapack, remove its `server/datapacks/<slug>/` directory (the next `sync_datapacks` run automatically prunes `data/world/datapacks/<slug>/` via `data/.mc-sync-datapacks.json`):

```bash
# Preview removal:
python3 .agents/plugins/minecraft-dev/skills/minecraft-datapack-harness-manager/scripts/remove_datapack_harness.py <slug> --dry-run

# Remove datapack slice:
python3 .agents/plugins/minecraft-dev/skills/minecraft-datapack-harness-manager/scripts/remove_datapack_harness.py <slug>
```
