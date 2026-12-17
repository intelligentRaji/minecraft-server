---
name: task-intake
description: >-
  Pre-flight decision framework for how to think and set up work before editing
  files: classifying a request (tracked issue, tracked spike, ad-hoc change, or
  large feature), deciding whether to create a new branch and from which base,
  syncing GitHub tracking, and loading the right domain skill. When to use:
  whenever the user assigns a new code, config, or doc task before modifying any
  files. Don't use when: answering pure read-only questions, running live server
  operations with no file edits, or continuing mid-task on an already-configured
  branch.
---

# Task Intake & Pre-Flight Decision Flow

Before editing any file for a user request, walk through these five decisions in order.

---

## 1. Classify the Request

| Request Type | Signals | Default Action |
| :--- | :--- | :--- |
| **Tracked GitHub Issue (non-spike)** | User cites `#<N>`, a Kanban card, or an active milestone/epic task (not labeled `spike`, including `documentation` consolidation tasks). | Read the issue, follow `github-task-workflow` + `project-branch-conventions`, and branch from its parent branch. |
| **Tracked Spike Issue** | GitHub issue labeled `spike` (never combined with `documentation` or other Type labels). | Follow `spike-execution` (goal: learn & de-risk; `spike/<issue>-<slug>` is never merged and skipped for read-only spikes — record findings in the issue, and use `docs/<issue>-<slug>` PR when standalone or adding an artifact) + `github-task-workflow` for Kanban sync. |
| **Ad-Hoc Small Change** | Casual file edit with no issue (e.g., *"add a mod config"*, *"fix this typo"*). | Do **not** create a GitHub issue unprompted; branch cleanly off `develop` using `feat|fix|docs|chore/<short-slug>`. |
| **Large / Multi-Step Effort** | Spans multiple components or milestones with no issue yet (including untracked experiments worth tracking). | Clarify scope and ask whether the user wants it tracked via `project-issue-conventions` before coding. |

---

## 2. Check Git State & Decide the Branch

Check the current branch (`git branch --show-current`) before touching files:

- **On `main`, `develop`, or an unrelated branch?** → Create a new branch from the proper base (`develop`, `initiative/*`, or `epic/*`) per **`project-branch-conventions`**.
- **Already on the matching task branch?** → Continue on it without creating a duplicate branch.
- **Dirty working tree from unrelated work?** → Stop and ask the user before switching branches or mixing changes.

---

## 3. Sync GitHub Tracking (Tracked Work Only)

- **If tracked:** Move the issue — and any ancestor `Sub-Epic`, `Epic`, or `Initiative` cards still in `Todo` — to **`In Progress`** on Project #2 per **`github-task-workflow`**.
- **If ad-hoc:** Skip GitHub issue creation unless the user explicitly asks.

---

## 4. Load the Right Domain Skill Before Editing

Identify which domain owns the files you are about to touch and activate its skill first:
- Static mod configs (`server/mods/<slug>/`) → `minecraft-mod-harness-manager`
- Datapacks (`server/datapacks/<slug>/`) → `minecraft-datapack-harness-manager`
- Mod installation / modpack → `minecraft-mod-manager`
- Workspace skills (`.agents/skills/`) → `skill-creator`
- Python / Java / E2E tests → `python-testing`, `java-testing`, `e2e-testing`

---

## 5. Finish Cleanly

- Run **`lint-check`** (and relevant tests) before presenting your final response.
- If shipped ModSync client files changed and you are preparing to push/PR, check **`client-version-bump`**.
- Use Conventional Commits (matching `.commitlintrc.json`) and ask before pushing or opening/merging a PR.
