---
name: spike-execution
description: >-
  Standard procedure for executing tracked technical spike tasks (GitHub issues,
  project-board cards, or milestone verification spikes): branching from the
  active feature/integration branch, building throwaway in-workspace POCs directly
  in existing infrastructure (or spikes/ when standalone), recording empirical
  findings, and updating the issue and Kanban board. Activate ONLY when executing
  a tracked spike task — NEVER for internal agent thinking, quick read-only
  lookups, or routine codebase exploration.
---

# Technical Spike Execution Guide

Use this skill **only** when the user or project board assigns a **tracked spike task** (a time-boxed experiment verifying technical assumptions before design or implementation).

> **Strict Scope Boundary:** Do **not** activate this skill for internal agent reasoning, ad-hoc codebase research, or quick one-off checks during a normal coding task. It applies strictly to explicit spike tasks (e.g., a GitHub issue labeled `spike` or a milestone verification item).

---

## 1. Branching & Board Setup (Before Writing Any Code)

1. **Create a dedicated throwaway spike branch** from the active epic/integration branch (for example, `epic/ai-admin-helper` for AI Admin Helper tasks, or `develop` when no epic branch exists):
   - Naming convention: `spike/<issue-number>-<short-slug>` (e.g., `spike/72-script-runner-isolation`).
   - **Spike branches are never merged.** That isolation is what lets you prototype freely without risking `main`, `develop`, or the integration branch.
2. **Update the Kanban board** (if the task is tracked on a GitHub Project):
   - Move the spike card (and its parent epic if still in `Todo`) to **`In Progress`**.

---

## 2. In-Workspace POC Approach (Inspectable & Realistic)

Build the POC **directly inside the workspace** so the owner can inspect, edit, and run every file (never hide task-spike POCs in `/tmp` or external scratch folders):

- **Prefer existing tracked infrastructure when applicable:** If the spike tests a new feature, command, endpoint, or packaging change on an existing root-tracked component (e.g., `mods/`, `mc-ai-sidecar/`, `server/`), prototype directly inside that real directory/setup rather than rebuilding fake scaffolding in a separate folder. Since the spike branch will never be merged, modifying tracked modules on the spike branch is safe and gives realistic results.
- **Use `spikes/spike<N>-<short-slug>/` for standalone experiments & compose overrides:** When a spike tests a brand-new component, an isolated setup with no home in the repo yet, or a Docker Compose override (invoked via `docker compose -f deploy/local/docker-compose.yml -f spikes/...`), place it in `spikes/spike<N>-<short-slug>/` with a short `README.md` showing how to run it.

### Safety Rules
- **Never touch production or secrets:** Never modify `deploy/prod/`, read/commit `.env` secret files, push unreviewed changes to `prod`, or run mutating commands against `prod` (`mc-forge-server`, `--env prod`, `make prod-*`). *(Read-only `prod` checks require explicit owner approval per `minecraft-server-operations.md`.)*
- **Watch gitignored & local runtime state (`/deploy/`, `/assets/`, Docker tags):** Root `.gitignore` ignores `/deploy/` (which is a nested Git repository) and `/assets/`, so edits to `deploy/local/` (`docker-compose.yml`, `data/`, `modpack/`) or `assets/mods/` are **not** isolated by the root `spike/*` branch and persist after `git checkout`. Prefer tracked compose overrides under `spikes/` rather than editing `deploy/local/docker-compose.yml`; if you temporarily place throwaway jars or test data under `deploy/local/` or `assets/`, revert/reconcile them before switching back so `deploy/local/data/`, `deploy/local/modpack/`, `assets/mods/`, and `modpack.lock.json` stay drift-free. Tag any spike-built Docker images with a spike-specific tag (e.g., `make build TAG=spike-<N>`) so local `*:dev` images are not overwritten.
- **Clean up runtime artifacts:** Stop and remove temporary Docker containers, spike-tagged images, and networks created during the spike once verification finishes.
- **Keep it minimal:** Prove or disprove each checklist item in the issue with concrete observed output — do not polish throwaway code to production quality.

---

## 3. Recording Findings & Closing the Spike

1. **Commit the POC on the spike branch** so the owner can inspect or re-run it anytime (leaving the spike branch unmerged).
2. **Record empirical findings** (pass/fail per checklist item, observed outputs/numbers, gotchas, and engineering decisions) in the feature's findings doc (e.g., `docs/dev/<feature>_spikes.md`) on the integration branch — **never merge the throwaway spike code itself** (copy/cherry-pick only the findings doc or intentional artifacts like a command-tree snapshot).
3. **Update GitHub tracking:**
   - Post a concise summary comment on the spike's GitHub issue (referencing the spike branch name if helpful).
   - Close the issue as `completed` (once all checklist items are verified) and move its Kanban card to **`Done`**.
   - If the spike surfaces a new default or follow-up decision for an FRD/TDD issue, log it on that issue so doc updates are batched cleanly rather than churning NFR/HLD on every spike.
