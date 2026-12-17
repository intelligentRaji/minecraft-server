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

> **Strict Scope Boundary:** Do **not** activate this skill for internal agent reasoning, ad-hoc codebase research, or quick one-off checks during a normal coding task. It applies strictly to explicit tracked spike issues (labeled `spike`).

---

## 1. Branching & Board Setup (Before Writing Any Code)

1. **Create a dedicated throwaway spike branch** from the parent integration branch per **`project-branch-conventions`** (for example, `sub-epic/65-m0-spikes`, `epic/m0-spikes-and-frd`, `initiative/ai-admin-helper`, or `develop` if standalone):
   - Naming convention: `spike/<issue>-<short-slug>` (e.g., `spike/72-script-runner-isolation`).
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
- **Clean up runtime artifacts:** Stop and remove temporary Docker containers, spike-tagged images, and networks created during the spike once verification finishes.
- **Keep it minimal:** Prove or disprove each checklist item in the issue with concrete observed output — do not polish throwaway code to production quality.

---

## 3. Recording Findings & Closing the Spike

1. **Commit the POC on the `spike/*` branch** so the owner can inspect or re-run it anytime (leaving the `spike/*` branch unmerged).
2. **Deliver empirical findings via a clean `docs/*` branch + PR:** Never merge the throwaway `spike/*` branch and never commit findings directly to `develop` or a parent integration branch. Instead, branch `docs/<issue>-<short-slug>` from the parent integration branch, record the empirical findings (pass/fail per checklist item, observed outputs/numbers, gotchas, and engineering decisions) in `docs/dev/<feature>_spikes.md` (plus any intentional artifacts like a command-tree snapshot), and open a PR targeting the parent integration branch per **`project-branch-conventions`**.
3. **Update GitHub tracking** per **`github-task-workflow`**:
   - Post a concise summary comment on the spike's GitHub issue (referencing the unmerged `spike/*` branch and findings PR).
   - Once the findings PR is merged/accepted, close the issue as `completed`, move its Project #2 Kanban card to **`Done`**, and check parent `Sub-Epic` / `Epic` / `Initiative` rollup.
   - If the spike surfaces a new default or follow-up decision for an FRD/TDD issue, log it on that issue so doc updates are batched cleanly rather than churning NFR/HLD on every spike.
