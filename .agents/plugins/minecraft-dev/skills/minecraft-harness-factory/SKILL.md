---
name: minecraft-harness-factory
description: >-
  Shared closed-loop onboarding orchestration skill for building vertical Minecraft
  slices under server/mods/<slug>/ or server/datapacks/<slug>/ using the global
  agent-factory subagents (architect, implementer, reviewer) and the review-comments
  P0-P3 triage protocol, driven by the target domain skill's slice specification.
---

# Minecraft Harness Factory (`minecraft-harness-factory`)

Shared 6-stage closed-loop workflow for onboarding (or structurally rebuilding) a vertical slice—combining **Layer 1 (Non-AI Bridge)** and **Layer 2 (AI Harness)**—using your global `agent-factory` subagents (`architect`, `implementer`, `reviewer`) and the `review-comments` skill (`P0`–`P3` triage).

> **Small-Edit Fast Path:** Routine edits to an *already-onboarded* slice (changing config values, tuning parameters, or adding a localized invariant) do **not** require this 6-stage onboarding pipeline. Follow Step 1 / Step 3 of the target domain skill (`minecraft-mod-harness-manager` or `minecraft-datapack-harness-manager`) directly, then run unit tests, `--dry-run`, and linters.

---

## 1. Domain Spec Mapping (Required Before Stage 1)

Every subagent brief **must** point to the authoritative domain spec for `slice_type` so mod and datapack conventions are never mixed:

| `slice_type` | Domain Skill | Authoritative Spec Reference | Target Slice Root |
| :--- | :--- | :--- | :--- |
| **`mod`** | `minecraft-mod-harness-manager` | [mod-slice-spec.md](../minecraft-mod-harness-manager/references/mod-slice-spec.md) | `server/mods/<slug>/` |
| **`datapack`** | `minecraft-datapack-harness-manager` | [datapack-slice-spec.md](../minecraft-datapack-harness-manager/references/datapack-slice-spec.md) | `server/datapacks/<slug>/` |

---

## 2. Six-Stage Closed-Loop Onboarding Pipeline

Act as **orchestrator** (activating `review-comments` when triaging reviewer verdicts) and run the stages in strict order:

### Stage 1 — Research & Proportional Design (`architect`)
- Invoke `architect` (`TypeName="architect"`, read-only).
- Instruct `architect` to read the target domain spec (`mod-slice-spec.md` or `datapack-slice-spec.md`), inspect the relevant `deploy/local/data/` files or mod JARs (never touch `deploy/prod/` or read `.env` files), and produce a complete, proportional slice plan ending in `STATUS: PLAN_READY`.

### Stage 2 — Plan Review Gate (`reviewer`, Plan Review Mode)
- Invoke `reviewer` (`TypeName="reviewer"`, read-only) in **Plan Review Mode**.
- Instruct `reviewer` to audit `architect`'s plan strictly against the target domain spec (`P0`–`P3`).
- **Triage (`review-comments`):**
  - If `STATUS: NEEDS_REVISION` (in-scope `P0`/`P1`): send findings back to the existing `architect` via `send_message` and re-review until `STATUS: APPROVED`.
  - If `STATUS: APPROVED` (zero in-scope `P0`/`P1`): proceed immediately to Stage 3 (do not loop on `P2`/`P3`).

### Stage 3 — Build Layer 1: Non-AI Bridge (`implementer`)
- Invoke `implementer` (`TypeName="implementer"`) with the approved plan and the target domain spec.
- **Strict Layer 1 Boundary:** Explicitly forbid `implementer` from creating or modifying any Layer 2 AI files (`AGENTS.md`, `.agents/`, `SKILL.md`), `deploy/prod/`, or `.env`.
- Require `implementer` to run the domain spec's Layer 1 verification commands (isolated `unittest`, `--dry-run`, idempotency check, `ruff`, `pyright`) before returning `STATUS: DONE`.

### Stage 4 — Audit Layer 1 (`reviewer`, Implementation Review Mode)
- Invoke `reviewer` (`TypeName="reviewer"`) in **Implementation Review Mode** against the Layer 1 deliverables and the domain spec's Layer 1 audit checklist.
- Require `reviewer` to verify security/secret guards, schema/config completeness, atomic placement/pruning or key-merge behavior, domain boundary (zero Layer 2 files touched), and test/linter results (`VERIFIED_DYNAMIC` / `VERIFIED_STATIC_ONLY` / `UNVERIFIED`).
- **Triage (`review-comments`):** Loop in-scope `P0`/`P1` findings back to the Stage 3 `implementer` via `send_message` until `STATUS: APPROVED`.

### Stage 5 — Author Layer 2: AI Harness (`implementer`)
- Launch a **fresh** `implementer` (`TypeName="implementer"`, distinct role e.g. `"Layer 2 Harness Author"`) with the approved Layer 1 files and the target domain spec's Layer 2 rules.
- **Strict Layer 2 Boundary:**
  - Author **only** `<slice_root>/AGENTS.md` and `<slice_root>/.agents/skills/<slug>-<suffix>/SKILL.md`.
  - Explicitly forbid editing any Layer 1 bridge files (`configs/`, `pack/`, `manifest.toml`, `config.toml`, `schema.py`, `sync.py`, `test_sync.py`), placing scripts in `.agents/`, registering root `.agents/skills.json`, or mentioning meta-architecture / `sync.py` / manual syncing.

### Stage 6 — Audit Layer 2 (`reviewer`, Implementation Review Mode)
- Invoke `reviewer` (`TypeName="reviewer"`) in **Implementation Review Mode** against the domain spec's Layer 2 audit checklist.
- Verify placement (`AGENTS.md` at slice root), zero scripts in `.agents/`, zero sync/meta-architecture leaks, complete security/invariant coverage cross-checked against Layer 1, accurate `reload_scope` / restart guidance, and clear `SKILL.md` frontmatter & domain schemas.
- **Triage (`review-comments`):** Loop in-scope `P0`/`P1` findings back to the Stage 5 `implementer` via `send_message` until `STATUS: APPROVED`.

---

## 3. Post-Pipeline Local Validation
Once Stage 6 returns `STATUS: APPROVED`:
- Validate live on `local` with `make local-restart` (`mc-forge-local`), confirm `make local-logs` reports `DedicatedServer: Done (...s)!`, and verify runtime placement (e.g., `/datapack list enabled` for datapacks or config boot logs for mods).
- Remind the user that `prod` (`mc-forge-server`) requires merging to `main` so `mc-server:prod` rebuilds, followed by user-confirmed `cd deploy/prod && make update`.

---

## 4. Portability Fallback (Environments Without Global `agent-factory`)
If `architect`, `implementer`, or `reviewer` are not available in `<subagents>` on another host, execute **Stages 1–6 sequentially in the main agent**, strictly honoring the target domain spec (`mod-slice-spec.md` or `datapack-slice-spec.md`), Layer 1 vs. Layer 2 separation, and every verification command and audit check.
