---
name: spike-execution
description: >-
  Standard procedure for executing tracked technical spike issues (labeled
  spike): throwaway branch isolation, in-workspace POC placement, gitignored
  and Docker safety rules, and delivering empirical findings via a clean docs
  PR without merging throwaway code. When to use: ONLY when executing a tracked
  spike issue (e.g., a GitHub issue labeled spike). Don't use when: doing
  informal codebase exploration or quick read-only checks, authoring a new
  spike issue, or working on normal feature, bug, doc, or chore tasks.
---

# Technical Spike Execution Guide

Use this skill **only** when the user or project board assigns a **tracked spike task** (a time-boxed experiment verifying technical assumptions before design or implementation).

> **Strict Scope Boundary:** Do **not** activate this skill for internal agent reasoning, ad-hoc codebase research, quick one-off checks during a normal coding task, or `documentation`-labeled consolidation tasks (which deliver a normal `docs/<issue>-<short-slug>` PR). Per `project-issue-conventions`, `spike` is never combined with `documentation` or other Type labels.

## Main Goal of a Spike

A spike's goal is **learning and de-risking — not shipping production code**:
- Empirically prove or disprove technical assumptions against the real stack, surface hidden gotchas, and measure concrete numbers (latency, cost, limits).
- Lock in clear engineering decisions so downstream design (FRD/TDD) and implementation have zero guesswork.
- **Only findings & decisions are kept (never throwaway POC code):** The throwaway POC on `spike/*` is **never** merged. By default, record findings and decisions in a structured comment on the spike issue (plus follow-up defaults on target FRD/TDD issues) — no PR is needed per spike when a consolidation task exists and no repo file is produced. Open a clean `docs/<issue>-<short-slug>` PR only when consolidating into `docs/dev/<feature>_spikes.md`, for standalone spikes, or when delivering an intentional repo artifact (e.g., a command-tree snapshot).

---

## 1. Branching & Board Setup (Before Writing Any Code)

1. **Create a dedicated throwaway spike branch (only if writing POC code/scripts)** from the parent integration branch per **`project-branch-conventions`** (for example, `epic/68-technical-spikes`, `epic/m0-spikes-and-frd`, `initiative/ai-admin-helper`, or `develop` if standalone):
   - Naming convention: `spike/<issue>-<short-slug>` (e.g., `spike/72-script-runner-isolation`).
   - **Read-only / research spikes need no `spike/*` branch:** If the spike creates no POC files (e.g., pure inspection of live server configs, logs, or external docs), skip creating a throwaway branch and record findings directly in the issue.
   - **Spike branches are never merged.** That isolation is what lets you prototype freely without risking `main`, `develop`, or any parent integration branch.
2. **Sync the Kanban board** per **`github-task-workflow`**:
   - Move the spike card — and any ancestor `Sub-Epic`, `Epic`, or `Initiative` cards still in `Todo` — to **`In Progress`** on Project #2.

---

## 2. In-Workspace POC Approach (Inspectable & Realistic)

Build the POC **directly inside the workspace** so the owner can inspect, edit, and run every file (never hide task-spike POCs in `/tmp` or external scratch folders):

- **Prefer existing tracked infrastructure when applicable:** If the spike tests a new feature, command, endpoint, or packaging change on an existing root-tracked component (e.g., `mods/`, `mc-ai-sidecar/`, `server/`), prototype directly inside that real directory/setup rather than rebuilding fake scaffolding in a separate folder. Since the spike branch will never be merged, modifying tracked modules on the spike branch is safe and gives realistic results.
- **Use `spikes/spike<N>-<short-slug>/` for standalone experiments & compose overrides:** When a spike tests a brand-new component, an isolated setup with no home in the repo yet, or a Docker Compose override (invoked via `docker compose -f deploy/local/docker-compose.yml -f spikes/...`), place it in `spikes/spike<N>-<short-slug>/` with a short `README.md` showing how to run it.

### Safety Rules
- **Watch gitignored & local runtime state (`/deploy/`, `/assets/`, Docker tags):** Root `.gitignore` ignores `/deploy/` (which is a nested Git repository) and `/assets/`, so edits to `deploy/local/` (`docker-compose.yml`, `data/`, `modpack/`) or `assets/mods/` are **not** isolated by the root `spike/*` branch and persist after `git checkout`. Prefer tracked compose overrides under `spikes/` rather than editing `deploy/local/docker-compose.yml`; if you temporarily place throwaway jars or test data under `deploy/local/` or `assets/`, revert/reconcile them before switching back so `deploy/local/data/`, `deploy/local/modpack/`, `assets/mods/`, and `modpack.lock.json` stay drift-free. Tag any spike-built Docker images with a spike-specific tag (e.g., `make build TAG=spike-<N>`) so local `*:dev` images are not overwritten.
- **Clean up runtime & gitignored build/cache artifacts:**
  - Stop and remove temporary Docker containers, spike-tagged images, and networks created during the spike once verification finishes.
  - Always pass `--user $(id -u):$(id -g)` to Docker build/test containers (e.g., `gradle:8.8-jdk17`) so generated `build/` directories are host-owned rather than `nobody:nogroup`.
  - After committing the POC and switching off the `spike/*` branch, run `git status --ignored -s` and remove any leftover gitignored build/cache directories created by the spike (e.g., `mods/<spike-mod>/build/`, `spikes/*/.pytest_cache/`, `__pycache__/`), since `git checkout` only removes tracked files.
- **Keep it minimal:** Prove or disprove each checklist item in the issue with concrete observed output — do not polish throwaway code to production quality.

---

## 3. Recording Findings & Closing the Spike

1. **Commit the POC on the `spike/*` branch** (when code/scripts were written) so the owner can inspect or re-run it anytime, then switch back to the parent branch and clean up any leftover gitignored build/cache folders (`git status --ignored -s`). Keep local unmerged `spike/*` branches only until the parent Sub-Epic/Epic closes (or delete once consolidated into `docs/dev/<feature>_spikes.md`); never push or merge `spike/*`.
2. **Record empirical findings & decisions:**
   - **Default (issue description + comment):** Check off completed `- [x]` items and record a structured Findings & Decisions summary directly in the spike issue (in the issue body and/or a closing comment — pass/fail per checklist item, observed outputs/numbers, gotchas, engineering decisions, and the unmerged `spike/*` branch name if any). No PR is required for individual spikes when a consolidation task exists and no repo file is produced.
   - **When committing repo docs/artifacts (`docs/*` PR):** Never merge `spike/*` and never commit findings directly to `develop` or a parent integration branch. Instead, branch `docs/<issue>-<short-slug>` from the parent integration branch to update `docs/dev/<feature>_spikes.md` (when consolidating or for standalone spikes) or add an intentional data artifact (e.g., `brigadier-commands.json`), and open a PR per **`project-branch-conventions`**.
3. **Update GitHub tracking** per **`github-task-workflow`**:
   - If the spike surfaces a new default or follow-up decision for an FRD/TDD issue, log it on that target issue so doc updates are batched cleanly rather than churning NFR/HLD on every spike.
   - Once the findings comment is posted (and any `docs/*` PR is merged/accepted), close the issue as `completed`, move its Project #2 Kanban card to **`Done`**, and check parent `Sub-Epic` / `Epic` / `Initiative` rollup.
