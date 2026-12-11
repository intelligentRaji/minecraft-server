# Refactoring Plan: Unified `minecraft-harness-factory` Skill Using Global `agent-factory`

> **Companion To:**
> - [mod_harness_architecture.md](./mod_harness_architecture.md) *(Per-Mod Vertical Slice Specification)*
> - [minecraft_mod_harness_config_tdd.md](./minecraft_mod_harness_config_tdd.md) *(Global Multi-Mod Architecture)*
> - [minecraft_datapack_harness_plan.md](./minecraft_datapack_harness_plan.md) *(Global Datapack Architecture)*
>
> **Scope:** Retire all 10 duplicate repo-local subagents under `.agents/plugins/minecraft-dev/agents/` (5 mod agents + 5 datapack agents) and replace them with **1 shared orchestration skill** (`minecraft-harness-factory`) driving the global `agent-factory` subagents (`architect`, `implementer`, `reviewer` + `review-comments`) alongside **2 focused domain skills** (`minecraft-mod-harness-manager`, `minecraft-datapack-harness-manager`).  
> **Status:** Implemented & Verified

---

## 1. Motivation & Design Rationale

Currently `.agents/plugins/minecraft-dev/agents/` defines **10 bespoke subagents** split into two nearly identical 5-agent pipelines:
- **Mod pipeline (5):** `minecraft-mod-harness-manager`, `mod-bridge-engineer`, `mod-bridge-reviewer`, `mod-harness-architect`, `mod-harness-reviewer`
- **Datapack pipeline (5):** `minecraft-datapack-harness-manager`, `datapack-bridge-engineer`, `datapack-bridge-reviewer`, `datapack-harness-architect`, `datapack-harness-reviewer`

Meanwhile, the user's global `agent-factory` plugin (`~/.gemini/config/plugins/agent-factory/`) already provides a stronger, general-purpose four-stage factory (`architect`, `implementer`, `reviewer`, plus the `review-comments` `P0`–`P3` triage skill).

### Benefits of Refactoring to Skills + Global `agent-factory`
1. **10 repo-local subagents → 0:** Every plugin subagent is injected into the `<subagents>` system prompt on every conversation. Removing all 10 eliminates prompt bloat across every turn.
2. **Single orchestration workflow:** Mod and datapack onboarding share the exact same closed-loop stages (Research → Plan Review → Layer 1 Bridge → Layer 1 Audit → Layer 2 AI Harness → Layer 2 Audit).
3. **Stronger quality gates for free:** Reusing `architect`, `implementer`, and `reviewer` brings Plan Review Mode, `P0`–`P3` severity calibration (preventing nitpick loops while never hiding `P0`/`P1` security bugs), parallel reviewer fan-out, and `VERIFIED_DYNAMIC` / `VERIFIED_STATIC_ONLY` / `UNVERIFIED` coverage checks.
4. **Domain isolation preserved:** Mod-specific and datapack-specific rules remain strictly separated in two on-demand skills + reference specs, preventing cross-contamination (e.g., never putting `manifest.toml` in a mod or forgetting Pydantic v2 in a datapack).
5. **Portable fallback:** Because `agent-factory` lives in `~/.gemini/config/plugins/agent-factory/` rather than this repository, `minecraft-harness-factory/SKILL.md` includes a concise fallback rule: if `architect`/`implementer`/`reviewer` are unavailable on a fresh machine, the main agent executes the same 6 stages directly using the domain spec as its checklist.

---

## 2. Before vs. After Plugin Layout

### Before (10 Custom Subagents)
```text
.agents/plugins/minecraft-dev/
├── plugin.json
├── agents/                                        # 10 nearly identical subagents (loaded every turn)
│   ├── minecraft-mod-harness-manager/agent.md
│   ├── mod-bridge-engineer/agent.md
│   ├── mod-bridge-reviewer/agent.md
│   ├── mod-harness-architect/agent.md
│   ├── mod-harness-reviewer/agent.md
│   ├── minecraft-datapack-harness-manager/agent.md
│   ├── datapack-bridge-engineer/agent.md
│   ├── datapack-bridge-reviewer/agent.md
│   ├── datapack-harness-architect/agent.md
│   └── datapack-harness-reviewer/agent.md
├── rules/
│   ├── minecraft-mod-configuration.md
│   ├── minecraft-mod-installation.md
│   └── minecraft-datapack-configuration.md
└── skills/
    ├── minecraft-gdrive-sync/
    ├── minecraft-mod-manager/
    ├── minecraft-mod-harness-manager/
    └── minecraft-datapack-harness-manager/
```

### After (0 Custom Subagents, 1 Shared Factory Skill + 2 Domain Skills)
```text
.agents/plugins/minecraft-dev/
├── plugin.json
├── rules/                                         # Unchanged always-on guardrails
│   ├── minecraft-mod-configuration.md
│   ├── minecraft-mod-installation.md
│   └── minecraft-datapack-configuration.md
└── skills/
    ├── minecraft-gdrive-sync/
    ├── minecraft-mod-manager/
    ├── minecraft-harness-factory/                 # NEW: Shared 6-stage workflow driving global agent-factory
    │   └── SKILL.md
    ├── minecraft-mod-harness-manager/             # Domain skill (mod lifecycle + mod spec)
    │   ├── SKILL.md
    │   ├── references/
    │   │   └── mod-slice-spec.md                  # Full Layer 1 & Layer 2 contract & audit checklists
    │   └── scripts/
    │       └── remove_mod_harness.py
    └── minecraft-datapack-harness-manager/        # Domain skill (datapack lifecycle + datapack spec)
        ├── SKILL.md
        ├── references/
        │   └── datapack-slice-spec.md             # Full Layer 1 & Layer 2 contract & audit checklists
        └── scripts/
            └── remove_datapack_harness.py
```

---

## 3. Shared Orchestration Workflow (`minecraft-harness-factory/SKILL.md`)

When onboarding a new slice (or performing a major structural rebuild) for `slice_type` ∈ `{"mod", "datapack"}` and target `<slug>`:

```mermaid
flowchart TD
    Start["Trigger: Onboard mod or datapack <slug>\nLoad domain skill + references/<type>-slice-spec.md"]
    S1["Stage 1: architect (read-only)\nResearch deploy/local/data/ or JARs\nProduce slice plan -> STATUS: PLAN_READY"]
    S2["Stage 2: reviewer (Plan Review Mode)\nAudit plan vs <type>-slice-spec.md (P0-P3)"]
    S3["Stage 3: implementer (Layer 1 — Bridge ONLY)\nBuild non-AI bridge + unit tests\nNo AGENTS.md or .agents/ edits -> STATUS: DONE"]
    S4["Stage 4: reviewer (Impl Review — Layer 1)\nAudit security, schema, tests, dry-run, idempotency (P0-P3)"]
    S5["Stage 5: implementer (Layer 2 — AI Harness ONLY)\nAuthor <slice>/AGENTS.md + .agents/skills/<slug>-<suffix>/SKILL.md\nNo Layer 1 edits -> STATUS: DONE"]
    S6["Stage 6: reviewer (Impl Review — Layer 2)\nAudit placement, zero scripts, domain hygiene, invariants (P0-P3)"]
    Done["Done: Ready for local boot validation\n(make local-restart + logs/RCON)"]

    Start --> S1 --> S2
    S2 -->|"NEEDS_REVISION (P0/P1)"| S1
    S2 -->|"APPROVED"| S3 --> S4
    S4 -->|"NEEDS_REVISION (P0/P1)"| S3
    S4 -->|"APPROVED"| S5 --> S6
    S6 -->|"NEEDS_REVISION (P0/P1)"| S5
    S6 -->|"APPROVED"| Done
```

### Key Orchestration Rules in `minecraft-harness-factory/SKILL.md`
1. **Always pass the exact domain spec path** (`mod-slice-spec.md` or `datapack-slice-spec.md`) in every `invoke_subagent` prompt so `architect`, `implementer`, and `reviewer` read the authoritative contract for that slice type.
2. **Strict Layer Isolation Between Stages 3–4 and Stages 5–6:**
   - During **Stage 3 (`implementer`, Layer 1)**: Explicitly forbid creating or modifying `AGENTS.md`, `.agents/`, or `SKILL.md`.
   - During **Stage 5 (`implementer`, Layer 2)**: Explicitly forbid modifying Layer 1 bridge files (`configs/`, `pack/`, `manifest.toml`, `config.toml`, `schema.py`, `sync.py`, `test_sync.py`).
   - Spawn a fresh `implementer` (or distinct brief) for Layer 2 so Layer 2 is strictly verified against the approved Layer 1 files without leaking sync/meta-architecture prose.
3. **`P0`–`P3` Triage (`review-comments` skill):**
   - Only loop on in-scope `P0` or `P1` findings (`STATUS: NEEDS_REVISION`); never loop on `P2`/`P3` advisory comments.
4. **Small-Edit Fast Path (No Over-Orchestration):**
   - Routine config edits to an *already-onboarded* mod or datapack (e.g., changing a value in `configs/` or `pack/`, or adding one simple invariant) do **not** require the full 6-stage onboarding pipeline—just follow Step 1 / Step 3 of the domain skill directly and run tests + dry-run + linters.
5. **Portability Fallback:**
   - If `architect`, `implementer`, or `reviewer` are not available in `<subagents>` on another machine, execute the exact same Stage 1 → Stage 6 sequence and checklists directly in the main agent.

---

## 4. Preserving 100% of Domain Contracts (Zero Checklist Loss)

Every rule from the 10 retired agent definitions is consolidated into two concise reference specs:

### 4.1 `minecraft-mod-harness-manager/references/mod-slice-spec.md`
Captures all mod-specific rules previously spread across `minecraft-mod-harness-manager`, `mod-bridge-engineer`, `mod-bridge-reviewer`, `mod-harness-architect`, and `mod-harness-reviewer`:
- **Target paths:** `server/mods/<slug>/` (`configs/`, `sync.py`, `test_sync.py`, `AGENTS.md`, `.agents/skills/<slug>-config/SKILL.md`).
- **Research inputs:** `deploy/local/data/config/`, `deploy/local/data/world/serverconfig/`, `.agents/plugins/minecraft-ops/rules/minecraft-server-operations.md` (never touch `deploy/prod/` or `.env`).
- **3-Tier Classification:** Pure Static (`os.replace()`), Mixed Static + Runtime State (key-level merge preserving live keys), Excluded Runtime State & Secrets.
- **Layer 1 Requirements:** Reuse `server/mods/_bridge/` (`resolve_data_dir`, `validate_static_configs`, `apply_static_files`, `run_sync_cli`), self-explanatory `ValueError` rationales (no redundant comments), atomic writes preserving mode & UID/GID, isolated `unittest` suite (`python3 -m unittest server/mods/<slug>/test_sync.py -v`), `--dry-run`, and two-run idempotency (`0 changed`).
- **Layer 2 Requirements:** `AGENTS.md` at mod root (not `.agents/`), zero scripts inside `.agents/`, no root `.agents/skills.json`, zero sync/meta-architecture mentions, `server/mods/<slug>/...` paths, environment-agnostic restart guidance, complete security/invariant coverage, accurate `SKILL.md` frontmatter (`name: <slug>-config`).

### 4.2 `minecraft-datapack-harness-manager/references/datapack-slice-spec.md`
Captures all datapack-specific rules previously spread across `minecraft-datapack-harness-manager`, `datapack-bridge-engineer`, `datapack-bridge-reviewer`, `datapack-harness-architect`, and `datapack-harness-reviewer`:
- **Target paths:** `server/datapacks/<slug>/` (`manifest.toml`, `pack/` [default Mode A] or `config.toml` [Mode B exception], `schema.py`, `sync.py`, `test_sync.py`, `AGENTS.md`, `.agents/skills/<slug>-datapack/SKILL.md`).
- **Mode Selection Rule:** **Default to Mode A (`static`)** (raw Minecraft JSONs in `pack/` validated by pure Pydantic v2 models in `schema.py`, zero JSON builders); allow **Mode B (`compiled`)** *only* when explicitly requested or when generating many repetitive JSON files from one shared template.
- **Layer 1 Requirements:** Pure declarative data (never `.py` configs), strict Pydantic v2 (`ConfigDict(extra="forbid", strict=True)`, `model_rebuild()` for recursive models, self-explanatory `ValueError` rationales), `pack_format == 15`, strict lowercase `ResourceLocation` and `data/<ns>/...` paths, accurate `required_mods` (excluding `"minecraft"`) and `reload_scope` (`reload` | `restart` | `restart_new_chunks`), reuse `server/datapacks/_bridge/`, atomic sync with intra-pack stale-file pruning, secret/symlink/archive guards, isolated `unittest` suite (`uv run --no-sync python -m unittest server/datapacks/<slug>/test_sync.py -v`), `--dry-run`, idempotency, `ruff`, and `pyright`.
- **Layer 2 Requirements:** `AGENTS.md` at datapack root, zero scripts inside `.agents/`, zero sync/meta-architecture mentions, `server/datapacks/<slug>/...` paths, truthful `reload_scope` guidance, complete security/exclusion coverage, accurate `SKILL.md` frontmatter (`name: <slug>-datapack`).

---

## 5. Exact File Change Manifest

| Action | Path | Purpose |
| :--- | :--- | :--- |
| **Create** | `.agents/plugins/minecraft-dev/skills/minecraft-harness-factory/SKILL.md` | Shared 6-stage onboarding orchestration skill using global `agent-factory` (`architect`, `implementer`, `reviewer` + `review-comments`) + portability fallback. |
| **Create** | `.agents/plugins/minecraft-dev/skills/minecraft-mod-harness-manager/references/mod-slice-spec.md` | Authoritative Layer 1 & Layer 2 specification and audit checklist for `server/mods/<slug>/`. |
| **Create** | `.agents/plugins/minecraft-dev/skills/minecraft-datapack-harness-manager/references/datapack-slice-spec.md` | Authoritative Layer 1 & Layer 2 specification and audit checklist for `server/datapacks/<slug>/` (with Mode A default rule). |
| **Update** | `.agents/plugins/minecraft-dev/skills/minecraft-mod-harness-manager/SKILL.md` | Point Step 2 (Onboarding) to `minecraft-harness-factory` + `references/mod-slice-spec.md` instead of the deleted 5 mod agents. |
| **Update** | `.agents/plugins/minecraft-dev/skills/minecraft-datapack-harness-manager/SKILL.md` | Point Step 2 (Onboarding) to `minecraft-harness-factory` + `references/datapack-slice-spec.md` instead of the deleted 5 datapack agents. |
| **Delete** | `.agents/plugins/minecraft-dev/agents/` *(all 10 subagent directories)* | Remove all duplicate mod & datapack agent definitions. |
| **Update** | `docs/dev/minecraft_mod_harness_config_tdd.md` | Update Section 3/4 references from the 5 repo-local mod agents to `minecraft-harness-factory` + global `agent-factory`. |
| **Update** | `docs/dev/minecraft_datapack_harness_plan.md` | Update Section 2/5/7 references from the 5 repo-local datapack agents to `minecraft-harness-factory` + global `agent-factory`. |

---

## 6. Phased Execution & Verification Plan

1. **Phase 1 — Create Specs & Shared Factory Skill (Non-Destructive):**
   - Write `references/mod-slice-spec.md`, `references/datapack-slice-spec.md`, and `minecraft-harness-factory/SKILL.md`.
   - Cross-check every single checklist item from all 10 existing `agent.md` files to guarantee zero lost rules.
2. **Phase 2 — Rewire Both Domain Skills:**
   - Update `minecraft-mod-harness-manager/SKILL.md` and `minecraft-datapack-harness-manager/SKILL.md` to delegate onboarding to `minecraft-harness-factory` + their respective `references/*-slice-spec.md`.
3. **Phase 3 — Delete Retired Repo-Local Agents & Update Docs:**
   - Remove `.agents/plugins/minecraft-dev/agents/` (all 10 custom subagent folders).
   - Update `docs/dev/minecraft_mod_harness_config_tdd.md` and `docs/dev/minecraft_datapack_harness_plan.md`.
4. **Phase 4 — Verification:**
   - Run `grep` across `.agents/`, `docs/`, `AGENTS.md`, and `server/` to confirm zero dangling references to any of the 10 removed agent names or paths.
   - Verify all Markdown `file://` links resolve to existing files.
   - Run `uv run --no-sync ruff check .` and `uv run --no-sync pyright` to confirm repository health.
   - Review `git status` / `git diff --stat` and commit cleanly on `develop`.
