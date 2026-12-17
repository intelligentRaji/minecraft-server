---
name: github-task-workflow
description: >-
  Runtime Kanban board and issue lifecycle workflow for tracked GitHub work on
  Project #2 (AI Powered Minecraft Servers, owner intelligentRaji): status
  invariants (Todo -> In Progress -> Done), 4-level ancestor cascading
  (Task -> Sub-Epic -> Epic -> Initiative), and parent rollup PRs before
  closing parents. When to use: whenever starting, updating, completing, or
  rolling up a tracked GitHub issue or Kanban card. Don't use when: drafting or
  creating new issues, choosing branch names or PR targets, handling ad-hoc
  untracked edits, or running the technical POC procedure of a spike issue.
---

# GitHub Task & Kanban Workflow

Standard lifecycle rules for keeping GitHub issues and **GitHub Project #2 (`AI Powered Minecraft Servers`, owner `intelligentRaji`)** strictly in sync across **Initiative (Level 0) → Epic (Level 1) → Sub-Epic (Level 2) → Task (Level 3)**.

*(For issue naming and templates, see `project-issue-conventions`; for branch hierarchy, naming, commits, and PR targeting, see `project-branch-conventions`; for `spike`-labeled issues, hand off execution to `spike-execution`.)*

---

## 1. Kanban Board & Issue State Invariants (Hard Rules)

Keep every GitHub issue and its Project #2 Kanban card strictly in sync:

| Kanban Status | Required Issue State | Rule |
| :--- | :--- | :--- |
| **`Todo`** | `OPEN` | Initial state for newly created or unstarted issues. |
| **`In Progress`** | `OPEN` | Move the task card — and all ancestor cards (`Sub-Epic`, `Epic`, `Initiative`) still in `Todo` — to **`In Progress`** *before* starting work. If blocked or waiting on user input, keep it `OPEN` in `In Progress` and post a brief status comment explaining what is awaited. |
| **`Done`** | **`CLOSED` (mandatory)** | **Never move a card to `Done` while its issue is still `OPEN`.** Close the issue first (`state: closed`), then immediately move the card to `Done` so closed issues never linger in `In Progress` or `Todo`. |

Additional state rules:
- **No premature closing:** Never close a leaf task while required `- [ ]` checklist items remain incomplete (unless the user explicitly approves deferring an item and you record it in the closing comment).
- **No premature parent rollup:** Never close a parent `Sub-Epic`, `Epic`, or `Initiative` (or move it to `Done`) while any child sub-issue is still `OPEN` **or** while its parent integration branch has unmerged commits.

---

## 2. Task Execution & Rollup Flow

### Starting a Tracked Task
1. Read the issue (`issue_read`), its `- [ ]` checklist, labels, and parent `Sub-Epic` / `Epic` / `Initiative` to identify the exact base branch (see `project-branch-conventions`).
   - **Spike handoff:** If the issue is labeled `spike`, follow **`spike-execution`** for branching, POC isolation, and findings delivery (while keeping Kanban status synced per Section 1).
2. Create the dedicated task branch per **`project-branch-conventions`** (bootstrapping any missing parent integration branch first if this is the first child task).
3. Move the task card — and any ancestor `Sub-Epic`, `Epic`, or `Initiative` cards still in `Todo` — to **`In Progress`** on **Project #2** (`projects_write` → `update_project_items`).

### Tracking Progress
1. Work through every `- [ ]` item in the issue description using Conventional Commits (see `project-branch-conventions`).
2. If a task surfaces a new default or follow-up decision for a later issue, log it as a comment on that target issue rather than scattering unrelated edits across the current task.

### Completing & Rolling Up
1. Open a Pull Request targeting the parent branch per **`project-branch-conventions`** (do **not** push or merge without explicit user confirmation). For individual `spike`-labeled issues, no PR is needed when findings are posted in the issue comment and batched into a consolidation task; if standalone or delivering a repo doc/artifact, open a clean `docs/<issue>-<short-slug>` PR and never merge `spike/*`.
2. Update the issue body to check off completed `- [x]` checklist items (and post a concise summary comment via `add_issue_comment` if findings/notes are not already captured in the body).
3. Once merged or accepted, **first** close the issue (`issue_write` with `state: "closed"`, `state_reason: "completed"`), and **then** move its Project #2 Kanban card to **`Done`** (`projects_write`).
   - *Note:* GitHub only auto-closes `Closes #<N>` on merges into the default branch (`main`/`develop`), so PRs merged into `epic/*` or `initiative/*` always require closing the issue explicitly here.
4. **Parent branch & issue roll-up:** When the last open child under a `Sub-Epic`, `Epic`, or `Initiative` closes and its Definition of Done is met:
   - First open and merge the parent rollup PR (`epic/<issue>-<slug> → epic/<slug>`, `epic/* → initiative/*`, or `initiative/* → develop`) once confirmed by the user.
   - **Only after that rollup PR is merged**, close the parent issue and move its Project #2 card to **`Done`**.
