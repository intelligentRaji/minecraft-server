# Implementation Plan: Server Datapack Bridge & AI Harness Architecture (`server/datapacks/`)

> **Companion To:**
> - [mod_harness_architecture.md](./mod_harness_architecture.md) *(Per-Mod Vertical Slice Specification)*
> - [minecraft_mod_harness_config_tdd.md](./minecraft_mod_harness_config_tdd.md) *(Global Multi-Mod Configuration Architecture)*
>
> **Scope:** End-to-end architecture and phased implementation plan for Git-tracked, Pydantic v2–validated Minecraft 1.20.1 datapacks under `server/datapacks/<slug>/`, automatic container-startup synchronization (`server/sync_datapacks/`), and per-datapack AI harnesses (`AGENTS.md` + `.agents/skills/<slug>-datapack/SKILL.md`), using `tf_larger_biomes` as the first reference slice.  
> **Status:** Implemented & Verified

---

## 1. Architectural Decision: Declarative JSON/TOML + Pydantic v2 vs. Pure Python Configs

A central design question is whether datapack configs should be **pure Python files using Pydantic objects** (`config.py`) or **declarative JSON/TOML files validated by Pydantic v2** (`schema.py`).

### Comparison

| Criterion | **Declarative JSON/TOML + Pydantic v2 Validation *(Recommended)*** | **Pure Python Configs (`config.py` using Pydantic models)** |
| :--- | :--- | :--- |
| **Native Minecraft alignment** | Minecraft 1.20.1 datapacks are JSON (`pack.mcmeta`, `data/<ns>/**/*.json`, optional `.mcfunction`). Raw JSON maps 1:1 to Mojang/mod docs and JAR dumps. | Adds an unnatural translation layer for deep recursive Mojang schemas (worldgen noise routers, loot tables, predicates, advancements). |
| **Security & auditability** | **Pure data, zero code execution.** Git diffs show exact configuration values; secret scanning and review are straightforward. | Importing human- or AI-edited `config.py` executes arbitrary Python at test/sync time. |
| **Validation ergonomics** | Replaces ~300–450 lines of manual `isinstance` boilerplate (cf. `server/mods/twilightforest/sync.py`) with concise, declarative **Pydantic v2 `BaseModel`** schemas (`extra="forbid"`, `strict=True`, `Field` bounds, `@model_validator` with self-explanatory `ValueError` rationales). | Same Pydantic typing, but mixes data edits with Python syntax/imports. |
| **Parameterized / generated packs** | Cleanly supported via **Mode B (`compiled`)**: a small declarative `config.toml` (e.g., `extra_zoom_layers = 1`) is validated by Pydantic v2 and deterministically compiled into Minecraft JSONs (which are also validated before placement). | Good for parameterized packs, but awkward for static JSON packs (recipes, tags, loot tables). |
| **AI agent editing** | Agents edit clean `.toml` / `.json` data files directly with zero risk of breaking Python imports or syntax in config data. | Higher risk of agents introducing imperative logic or side effects into config files. |

### Recommended Design: **Declarative Data + Pydantic v2 Schema (Dual Mode)**

1. **All human- and AI-editable configuration stays pure declarative data (`.toml` / `.json`)** — never arbitrary `.py` config modules.
2. **Every datapack slice defines a strict Pydantic v2 `schema.py`** (`ConfigDict(extra="forbid", strict=True)`) as the single source of truth for types, bounds, Minecraft 1.20.1 grammar, and cross-field invariants.
3. **Two slice modes cover every real Minecraft datapack cleanly (defaulting to Mode A):**
   - **Mode A — `static` (Raw Datapack, default):** `pack/` contains `pack.mcmeta` + `data/<namespace>/...` JSONs (and optional `.mcfunction` files) directly in Git. `schema.py` loads and validates every JSON file against Pydantic v2 models before atomic placement, with zero JSON-building code. Default for custom dimensions, recipes, tags, loot tables, advancements, and worldgen overrides (including `tf_larger_biomes`).
   - **Mode B — `compiled` (Parameterized Datapack, exception only):** `config.toml` (or `config.json`) holds concise high-level parameters. `schema.py` validates `config.toml` via Pydantic v2, deterministically renders `pack.mcmeta` + `data/<namespace>/.../*.json` in memory, and validates the rendered Minecraft JSON via Pydantic v2 before atomic placement. Use **only** when explicitly requested or when generating many repetitive JSON files from a shared template (e.g., dozens of cross-mod recipes, bulk recipe disabling, or shared loot-table injections).

### Runtime Pydantic Packaging in `mc-server`

`itzg/minecraft-server:latest` is Ubuntu 24.04 with system **Python 3.12.3 stdlib only** (`pydantic` is not pre-installed).

* **Recommended approach (Single-Source Validation at Dev, CI, `local`, and `prod` Boot):**
  Add `server/pyproject.toml` + `server/uv.lock` (`pydantic>=2.10,<3.0`) and a lightweight multi-stage dependency builder in [server/Dockerfile](../../server/Dockerfile):
  1. Stage `py-deps` (`FROM python:3.12-slim`) exports locked runtime deps from `server/pyproject.toml` + `server/uv.lock` (`uv export --frozen --no-dev --no-hashes --no-emit-project`) and installs binary wheels into `/opt/mc-sync/vendor` (~5 MB total: `pydantic`, `pydantic-core`, `annotated-types`, `typing-extensions`).
  2. Final `itzg/minecraft-server:latest` stage runs `COPY --from=py-deps /opt/mc-sync/vendor /opt/mc-sync/vendor` and sets `PYTHONPATH=/opt/mc-sync:/opt/mc-sync/vendor`.
  3. Zero `apt-get` overhead, zero broken venv symlinks across base images, and the **exact same locked Pydantic v2 version** runs identically in `make test`, CI, `local` live-mounted boot, and `prod` container startup.
* **Host / CI parity:** `server/pyproject.toml` + `server/uv.lock` mirrors `modsync_api/`, `mc-ai-sidecar/`, and `client/`, keeping root [pyproject.toml](../../pyproject.toml) strictly to `ruff` and `pyright` tooling.

---

## 2. Global System Topology

Datapack synchronization runs immediately after `sync_mods` and `sync_mod_configurations` inside `server/docker-entrypoint.sh`, sharing the same fail-fast, one-way, container-startup-only discipline.

```mermaid
flowchart TD
    subgraph ContainerBoot["1. Server Startup (mc-forge-local / mc-forge-server)"]
        Entry["/opt/mc-sync/docker-entrypoint.sh"]
        SyncMods["1. python3 -m sync_mods\n(Sync server jars -> /data/mods/)"]
        SyncModsCfg["2. python3 -m sync_mod_configurations\n(Sync server/mods/*/configs -> /data/config/)"]
        SyncDP["3. python3 -m sync_datapacks\n(Pydantic v2 validate + render + prune -> /data/world/datapacks/)"]
        StartMC["4. exec /start"]
        Entry --> SyncMods --> SyncModsCfg --> SyncDP --> StartMC
    end

    subgraph DatapackSlices["2. Per-Datapack Vertical Slices (server/datapacks/*/)"]
        Bridge["_bridge/\n(Shared Pydantic v2 models, atomic file sync,\nlowercase checks, pruning, secret guard)"]
        DP1["tf_larger_biomes/ (Mode B: compiled)\nmanifest.toml, config.toml, schema.py, sync.py, test_sync.py\nAGENTS.md + .agents/skills/tf_larger_biomes-datapack/"]
        DPN["<slug>/ (Mode A: static or Mode B: compiled)\nmanifest.toml, pack/ or config.toml, schema.py, sync.py, test_sync.py\nAGENTS.md + .agents/skills/<slug>-datapack/"]
    end

    subgraph RuntimeVolume["3. Live Server Volume (/data/)"]
        State["/data/.mc-sync-datapacks.json\n(Managed slug ledger — outside world/datapacks/)"]
        WorldDP["/data/world/datapacks/<slug>/\n(Atomic SHA-256 sync + intra-pack stale file pruning;\nunmanaged manual datapacks untouched)"]
    end

    subgraph GlobalAI["4. Global AI Platform (.agents/plugins/minecraft-dev/ + Global agent-factory)"]
        Rule["rules/minecraft-datapack-configuration.md\n(On-demand harness loading + dev-only static gate)"]
        Skill["skills/minecraft-datapack-harness-manager/\n(Lifecycle runbook + references/datapack-slice-spec.md\n+ remove_datapack_harness.py)"]
        Pipeline["skills/minecraft-harness-factory/\n(6-Stage Orchestration via global agent-factory:\narchitect -> reviewer -> implementer -> reviewer)"]
    end

    SyncDP -->|"Reads delivered modIds from /data/mods/\nRuns matching */sync.py in sorted order"| DP1
    SyncDP -->|"Runs matching */sync.py in sorted order"| DPN
    DP1 --> Bridge
    DPN --> Bridge
    Bridge -->|"Atomic sync & prune"| WorldDP
    SyncDP -->|"Tracks & prunes removed managed slugs"| State

    Rule -.->|"Loads target AGENTS.md & SKILL.md on demand"| DP1
    Rule -.->|"Loads target AGENTS.md & SKILL.md on demand"| DPN
    Skill --> Pipeline
    Pipeline -->|"Onboards / maintains / removes"| DatapackSlices
```

---

## 3. Repository & Per-Datapack Directory Layout

### 3.1 Global Additions

```text
server/
├── requirements-sync.txt                          # Pinned pydantic version for mc-server vendor layer
├── Dockerfile                                     # Multi-stage pydantic vendor + COPY datapacks & sync_datapacks
├── docker-entrypoint.sh                           # Runs sync_mods -> sync_mod_configurations -> sync_datapacks -> /start
├── sync_datapacks/                                # Global datapack runner (mirrors server/sync_mod_configurations/)
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py                                     # --dry-run, --data-dir, --datapack <slug>
│   ├── discovery.py                               # Discovers datapacks/*/sync.py + filters by required_mods vs data/mods/
│   ├── paths.py                                   # Resolves DATAPACKS_DIR, MC_DATA_DIR, world/datapacks/
│   ├── state.py                                   # Reads/writes /data/.mc-sync-datapacks.json & prunes removed managed packs
│   └── tests/
│       └── test_sync_datapacks.py
└── datapacks/
    ├── _bridge/                                   # Shared Pydantic v2 Datapack Bridge library
    │   ├── __init__.py
    │   ├── models.py                              # DatapackManifest, PackMcmeta, ResourceLocation, ReloadScope, PackMode
    │   ├── files.py                               # Atomic file placement, lowercase path guard, intra-pack stale file pruning
    │   ├── secrets.py                             # Secret key/pattern scanner (aligned with server/mods/_bridge/secrets.py)
    │   ├── validation.py                          # Pre-flight validation + Pydantic error formatting
    │   ├── cli.py                                 # Standard per-datapack --dry-run / apply CLI runner
    │   └── tests/
    │       ├── test_models.py
    │       ├── test_files.py
    │       └── test_validation.py
    └── tf_larger_biomes/                          # First reference slice (Mode B: compiled TOML -> JSON)
        ├── manifest.toml
        ├── config.toml
        ├── schema.py
        ├── sync.py
        ├── test_sync.py
        ├── AGENTS.md
        └── .agents/
            └── skills/
                └── tf_larger_biomes-datapack/
                    └── SKILL.md
```

### 3.2 Standard Per-Datapack Vertical Slice (`server/datapacks/<slug>/`)

```text
server/datapacks/<slug>/
├── ─── LAYER 1: NON-AI DATAPACK BRIDGE (Systems, Schemas, Placement & Tests) ───
├── manifest.toml                      # Declarative metadata (slug, pack_format=15, required_mods, reload_scope, mode)
├── pack/                              # [Mode A: static] pack.mcmeta + data/<namespace>/... JSON/mcfunction files
│   └── ...
├── config.toml                        # [Mode B: compiled] Declarative high-level knobs validated by schema.py
├── schema.py                          # Pydantic v2 models + strict domain invariants (self-explanatory errors)
├── sync.py                            # Validate with Pydantic (+ render if Mode B) -> atomic sync & intra-pack prune
├── test_sync.py                       # Isolated tests (valid/invalid Pydantic cases, dry-run, idempotency, pruning, secrets)
│
└── ─── LAYER 2: AI HARNESS (Pure Agent Rules & Domain Skill) ───────────────────
    ├── AGENTS.md                      # Datapack-root rules loaded on demand via minecraft-datapack-harness-manager
    └── .agents/
        └── skills/
            └── <slug>-datapack/
                └── SKILL.md           # Pure domain guide for configuring <slug> (zero Python scripts, zero sync steps)
```

---

## 4. Core Design Details & Minecraft 1.20.1 Invariants

### 4.1 Datapack Manifest Schema (`manifest.toml` → Pydantic v2 `DatapackManifest`)

Every datapack slice includes a `manifest.toml` validated by `server/datapacks/_bridge/models.py`:

```toml
slug = "tf_larger_biomes"
description = "Scale Twilight Forest biomes via additional biome_layer_stack zoom layers"
pack_format = 15
mode = "compiled"            # "static" | "compiled"
required_mods = ["twilightforest"]
reload_scope = "restart_new_chunks"  # "reload" | "restart" | "restart_new_chunks"
```

Enforced Pydantic v2 invariants in `_bridge/models.py`:
1. **`slug`:** Must match `^[a-z0-9][a-z0-9_-]{0,63}$` and **must equal the directory name** (`server/datapacks/<slug>/`).
2. **`pack_format`:** Must be strictly `15` (Minecraft 1.20.1 Forge datapack format; non-15 packs trigger version incompatibility warnings or fail to load).
3. **`required_mods`:** Non-empty lowercase Forge mod IDs (`^[a-z][a-z0-9_-]{1,63}$`), excluding `"minecraft"` (vanilla is always present). At startup, `sync_datapacks` checks `delivered_mod_ids` from `data/mods/*.jar` (reusing `extract_mod_ids_from_jar` logic from `sync_mod_configurations/discovery.py`) and omits/prunes any datapack whose required mod is absent.
4. **`reload_scope`:** Enum `Literal["reload", "restart", "restart_new_chunks"]`:
   - `"reload"` — recipes, loot tables, tags, advancements, predicates, functions (can be tested on `local` with RCON `/reload` after syncing, though `prod` still rolls out baked images).
   - `"restart"` — startup/world-load registries that do not rewrite existing chunks.
   - `"restart_new_chunks"` — worldgen/biome/dimension overrides that require restart **and** apply only to newly generated chunks (or after dimension reset).
5. **Minecraft 1.20.1 Path & Identifier Grammar (`_bridge/files.py` & `_bridge/models.py`):**
   - `ResourceLocation` constrained type: `^[a-z0-9_.-]+:[a-z0-9_./-]+$` (strictly lowercase).
   - Every relative path inside `data/` must contain only lowercase `[a-z0-9_./-]` characters (Minecraft rejects uppercase paths in datapacks).
   - `pack.mcmeta` must exist in the rendered/static payload and validate against `PackMcmeta` (`pack.pack_format == 15`, non-empty `pack.description`).
6. **Runtime Isolation, Pruning & Secret Guards:**
   - **Folder format (`data/world/datapacks/<slug>/`):** Chosen over `.zip` for deterministic SHA-256 comparison, minimal atomic file updates (`os.replace()` + UID/GID/mode preservation), and zero zip metadata drift.
   - **Intra-pack stale file pruning:** Any file present inside `data/world/datapacks/<slug>/` that is no longer in the validated payload is deleted (preventing ghost recipes or leftover worldgen overrides), and empty directories are cleaned up.
   - **Managed slug ledger (`data/.mc-sync-datapacks.json`):** Stored in `/data/` (**never** inside `data/world/datapacks/`, because Minecraft scans every direct child of `world/datapacks/` and logs errors for non-pack files). When a managed datapack slice is deleted from `server/datapacks/` or gated out by a missing `required_mods` dependency, `sync_datapacks` cleanly removes `data/world/datapacks/<slug>/` while leaving unmanaged/manual datapacks untouched.
   - **Forbidden entries & secret scanning:** Rejects symlinks, binary/archive/runtime extensions (`.jar`, `.zip`, `.db`, `.sqlite`, `.log`, `.gz`, `.tmp`, `.lock`, `.bak`), and credential patterns/keys in all text/JSON/TOML payloads.
   - **Docker image hygiene (`server/Dockerfile`):** Strips `test_*.py`, `AGENTS.md`, `.agents/`, and `_bridge/tests/` from `/opt/mc-sync/datapacks` during image build (exact mirror of `/opt/mc-sync/mod_configs`).
   - **Local live mount (`deploy/local/docker-compose.yml`):** Adds `- ../../server/datapacks:/opt/mc-sync/datapacks:ro` to `mc` so `make local-restart` picks up edits without rebuilding images.

---

## 5. Layer 2: AI Harness & Global Plugin Integration

Mirroring `server/mods/<slug>/` and `.agents/plugins/minecraft-dev/`:

### 5.1 Per-Datapack AI Harness (`server/datapacks/<slug>/`)
1. **`server/datapacks/<slug>/AGENTS.md` (at datapack root, loaded on demand):**
   - Configuration scope (`manifest.toml`, `config.toml` or `pack/`), `mode`, `required_mods`, and `reload_scope` warning (`reload` vs `restart` vs `restart_new_chunks`).
   - Mandatory Pydantic invariants and forbidden files/secrets.
2. **`server/datapacks/<slug>/.agents/skills/<slug>-datapack/SKILL.md` (pure domain skill):**
   - Explains **only** the datapack's domain parameters, Minecraft mechanics, tuning trade-offs (e.g., zoom level vs. landmark spacing), and invariants.
   - Zero Python scripts inside `.agents/` and zero sync/deployment instructions.

### 5.2 Global Plugin Extensions (`.agents/plugins/minecraft-dev/`)
1. **Always-on Rule — `.agents/plugins/minecraft-dev/rules/minecraft-datapack-configuration.md`:**
   - **Load Per-Datapack Harness On Demand:** Before inspecting, editing, or answering questions about `server/datapacks/<slug>/`, activate `minecraft-datapack-harness-manager` and read/follow `server/datapacks/<slug>/AGENTS.md` and `server/datapacks/<slug>/.agents/skills/<slug>-datapack/SKILL.md`.
   - **Source of Truth (`server/datapacks/<slug>/`):** Never edit managed datapacks directly inside `deploy/local/data/world/datapacks/` or `deploy/prod/data/world/datapacks/`.
   - **Dev-Only Static Gate (`local` First):** Datapack changes must be developed and validated on `local` (`mc-forge-local`) first, then merged to `main` so `mc-server:prod` rebuilds before rolling out on `prod`.
2. **Lifecycle Skill — `.agents/plugins/minecraft-dev/skills/minecraft-datapack-harness-manager/`:**
   - `SKILL.md`: 4-step lifecycle runbook (Configure existing datapack, Onboard new datapack via `minecraft-harness-factory`, Maintain `schema.py`/`sync.py`/`test_sync.py`, Remove datapack slice).
   - `references/datapack-slice-spec.md`: Authoritative Layer 1 & Layer 2 contract and audit checklists (including the Mode A `static` default / Mode B `compiled` exception rule).
   - `scripts/remove_datapack_harness.py`: Safely removes `server/datapacks/<slug>/` (with `--dry-run`).
3. **Shared Onboarding Workflow — `.agents/plugins/minecraft-dev/skills/minecraft-harness-factory/SKILL.md`:**
   - Drives the global `agent-factory` subagents (`architect`, `implementer`, `reviewer` + `review-comments` `P0`–`P3` triage) across Stages 1–6 (Research → Plan Review → Layer 1 Bridge → Layer 1 Audit → Layer 2 AI Harness → Layer 2 Audit), with a direct sequential fallback if global `agent-factory` is unavailable.

---

## 6. First Reference Slice: `server/datapacks/tf_larger_biomes/`

Migrates the `deploy/local/data/world/datapacks/tf_larger_biomes/` prototype into a tracked, Pydantic v2–validated **Mode A (`static`)** vertical slice:

* **`manifest.toml`:** `slug = "tf_larger_biomes"`, `pack_format = 15`, `mode = "static"`, `required_mods = ["twilightforest"]`, `reload_scope = "restart_new_chunks"`.
* **`pack/`:**
  - `pack/pack.mcmeta` (`pack_format: 15`)
  - `pack/data/twilightforest/twilight/biome_layer_stack/random_forest_biomes.json` (upstream Twilight Forest 4.3.2508 layer stack wrapped with +1 outer `twilightforest:zoom` layer at `salt: 1006`, `fuzzy: false` = 7 total zoom layers / 2× width / 4× area).
* **`schema.py` (Pydantic v2 — pure validation, zero JSON builder code):**
  - Recursive `BiomeLayerNode` discriminated union (`RandomBiomesLayer`, `KeyBiomesLayer`, `CompanionBiomesLayer`, `StabilizeLayer`, `BorderLayer`, `ZoomLayer`, with `model_rebuild()`).
  - `RandomForestBiomesStack(ZoomLayer)` enforces all 5 core Twilight Forest progression layers remain present, strict lowercase `ResourceLocation` biome IDs, `extra="forbid"`, `strict=True`, and total `twilightforest:zoom` count within `6..9` (vanilla 6 + `0..3` extra zooms; values `> 9` push boss biomes tens of thousands of blocks apart and can break progression inside bounded worlds like `prod`'s 40,000 × 40,000 border).
* **`sync.py`:** Calls `validate_static_datapack(DATAPACK_DIR, json_validators={TARGET_REL_PATH: RandomForestBiomesStack}, ...)` and atomically syncs/prunes into `data/world/datapacks/tf_larger_biomes/`.
* **`test_sync.py`:** Tests live `pack/` validation (7 zoom layers), Pydantic rejection of `< 6` or `> 9` zooms, extra keys, wrong types, uppercase biome IDs, secret leaks, `--dry-run`, apply, idempotency, and intra-pack stale file pruning.
* **`AGENTS.md` & `.agents/skills/tf_larger_biomes-datapack/SKILL.md`:** Document zoom scale math (`2^N` width, `4^N` area), landmark spacing impact, `prod` 40k border considerations, and `restart_new_chunks` semantics.

---

## 7. Phased Implementation Plan

### Phase 1 — Tooling, Pydantic Dependency & Container Wiring
* **Files to update/create:**
  - [server/pyproject.toml](../../server/pyproject.toml) & `server/uv.lock`: Declare and lock `pydantic>=2.10,<3.0` for `server/` (matching `modsync_api/`, `mc-ai-sidecar/`, and `client/`).
  - [ruff.toml](../../ruff.toml): Add `"sync_datapacks"` and `"datapacks"` to `known-first-party`.
  - [pyrightconfig.json](../../pyrightconfig.json): Add execution environments for `server/datapacks` and `server` pointing at `server/.venv/lib/python3.12/site-packages`.
  - [server/Dockerfile](../../server/Dockerfile): Add `py-deps` vendor stage (`/opt/mc-sync/vendor` exported from `pyproject.toml` + `uv.lock`), `ENV DATAPACKS_DIR=/opt/mc-sync/datapacks`, `PYTHONPATH=/opt/mc-sync:/opt/mc-sync/vendor`, `COPY sync_datapacks`, `COPY datapacks`, and strip `test_*.py`, `AGENTS.md`, `.agents/`, `_bridge/tests/`.
  - `deploy/local/docker-compose.yml`: Mount `../../server/datapacks:/opt/mc-sync/datapacks:ro` on `mc`.
* **Acceptance criteria:** `docker build` succeeds cleanly; `python3 -c "import pydantic; print(pydantic.__version__)"` succeeds inside the built `mc-server:dev` image; `uv run ruff check .` and `uv run pyright` pass.

### Phase 2 — Shared Pydantic v2 Datapack Bridge (`server/datapacks/_bridge/`)
* **Files to create:**
  - `server/datapacks/_bridge/{__init__.py, models.py, files.py, secrets.py, validation.py, cli.py}`
  - `server/datapacks/_bridge/tests/{test_models.py, test_files.py, test_validation.py}`
* **Key behaviors:**
  - Strict Pydantic v2 base models (`DatapackManifest`, `PackMcmeta`, `ResourceLocation`, `ReloadScope`, `PackMode`) with actionable error formatting.
  - Atomic file placement (`os.replace`, UID/GID/mode preservation), strict lowercase `data/` path guard, intra-pack stale file + empty directory pruning, forbidden entry/symlink guards, and secret scanning.
* **Acceptance criteria:** All `_bridge` unit tests pass via `uv run python -m unittest discover -s server/datapacks/_bridge/tests -p "test_*.py" -v`.

### Phase 3 — Global Startup Runner (`server/sync_datapacks/`) & Entrypoint
* **Files to create/update:**
  - `server/sync_datapacks/{__init__.py, __main__.py, cli.py, discovery.py, paths.py, state.py}`
  - `server/sync_datapacks/tests/test_sync_datapacks.py`
  - [server/docker-entrypoint.sh](../../server/docker-entrypoint.sh): Add `PYTHONPATH="${sync_dir}" python3 -m sync_datapacks` right after `sync_mod_configurations`.
* **Key behaviors:**
  - Discovers `server/datapacks/*/sync.py` in sorted order (with `--dry-run`, `--data-dir`, `--datapack <slug>`).
  - Validates each slice's `manifest.toml` and gates execution against `delivered_mod_ids` in `data/mods/*.jar`.
  - Tracks managed slugs in `data/.mc-sync-datapacks.json` and prunes removed or mod-gated managed datapacks from `data/world/datapacks/` without touching unmanaged packs.
  - Fails fast on any non-zero exit code so broken datapacks never boot the server.
* **Acceptance criteria:** Runner unit tests pass (discovery, mod-gating, fail-fast, dry-run, managed pruning, unmanaged pack preservation).

### Phase 4 — Reference Slice (`server/datapacks/tf_larger_biomes/`)
* **Files to create:**
  - `server/datapacks/tf_larger_biomes/{manifest.toml, config.toml, schema.py, sync.py, test_sync.py}`
  - `server/datapacks/tf_larger_biomes/AGENTS.md`
  - `server/datapacks/tf_larger_biomes/.agents/skills/tf_larger_biomes-datapack/SKILL.md`
* **Migration step on `local`:** Remove the manual prototype directory `deploy/local/data/world/datapacks/tf_larger_biomes/` once `sync_datapacks` is wired, let `make local-up` / `make local-restart` place it automatically, and verify `data/.mc-sync-datapacks.json` records `"tf_larger_biomes"`.
* **Acceptance criteria:** `test_sync.py` passes; `sync.py --dry-run` passes; `mc-forge-local` boots cleanly (`Done (...s)!`), `/datapack list enabled` shows `file/tf_larger_biomes (world)`, and `/locate structure` resolves all Twilight Forest progression landmarks cleanly.

### Phase 5 — Global AI Plugin Integration (`.agents/plugins/minecraft-dev/`)
* **Files to create/update:**
  - `.agents/plugins/minecraft-dev/rules/minecraft-datapack-configuration.md`
  - `.agents/plugins/minecraft-dev/skills/minecraft-harness-factory/SKILL.md`
  - `.agents/plugins/minecraft-dev/skills/minecraft-datapack-harness-manager/SKILL.md`
  - `.agents/plugins/minecraft-dev/skills/minecraft-datapack-harness-manager/references/datapack-slice-spec.md`
  - `.agents/plugins/minecraft-dev/skills/minecraft-datapack-harness-manager/scripts/remove_datapack_harness.py`
  - Update `.agents/plugins/minecraft-dev/plugin.json` description to include datapack bridges and harnesses.
  - Update `.agents/plugins/minecraft-ops/rules/minecraft-server-operations.md` dev-only boundary note to include `server/datapacks/<slug>/`.
* **Acceptance criteria:** Every skill/spec/rule path resolves cleanly; `remove_datapack_harness.py --dry-run tf_larger_biomes` previews cleanly without mutating files.

### Phase 6 — `Makefile`, CI Pipeline & Full Verification
* **Files to update:**
  - [Makefile](../../Makefile): Add datapack test commands (`sync_datapacks`, `datapacks/_bridge`, `datapacks/*/test_sync.py` via `uv run`) to `test`.
  - [.github/workflows/ci.yml](../../.github/workflows/ci.yml): Run datapack bridge, runner, and per-datapack test suites under `uv sync --group dev` / `uv run`.
  - [.github/workflows/lint.yml](../../.github/workflows/lint.yml): Confirm `uv run ruff check .` and `uv run pyright` cover `server/datapacks/` and `server/sync_datapacks/`.
* **End-to-end verification:**
  1. `make lint` (`ruff` + `pyright` zero errors)
  2. `make test` (all existing + new datapack suites pass)
  3. `docker compose -f deploy/local/docker-compose.yml --env-file deploy/local/.env.example config --quiet`
  4. `make local-up` → verify container boot log shows `sync_mods`, `sync_mod_configurations`, and `sync_datapacks` all completing cleanly and `DedicatedServer: Done`.
  5. RCON check on `local`: `datapack list enabled` includes `[file/tf_larger_biomes (world)]`.

---

## 8. Decisions to Confirm Before Implementation

1. **Config format (Dual Mode):** Confirm **Declarative JSON/TOML + Pydantic v2 `schema.py`** (supporting both Mode A raw `pack/` JSONs and Mode B compiled `config.toml` → JSON) over pure `.py` config files.
2. **Pydantic in `mc-server` image:** Confirm vendoring pinned `pydantic` (~5 MB) via a multi-stage `server/Dockerfile` layer so container boot runs the exact same Pydantic v2 validators as CI/tests.
3. **Top-level separation:** Confirm keeping datapacks under `server/datapacks/<slug>/` (parallel to `server/mods/<slug>/`) with its own `server/sync_datapacks/` runner and `minecraft-datapack-harness-manager` pipeline.
