---
name: github-task-workflow
description: >-
  Standard guidelines for working on GitHub epics, sub-epics, and tasks on the
  Kanban project board: branching rules for epics vs. tasks, Kanban status
  invariants (Todo -> In Progress -> Done), PR targeting, and parent-epic
  rollups. Activate when working on tracked GitHub issues or project-board tasks.
---

# GitHub Task & Branching Workflow

Standard conventions for branching across **Epics → Sub-Epics → Tasks** and keeping GitHub issues and the Kanban board in sync. *(For issue naming, 3-level hierarchy, labels, and body templates, see `project-issue-conventions`.)*

---

## 1. Branching Rules (Epics, Sub-Epics & Tasks)

```text
main (production releases only)
 └── develop (default integration branch)
      ├── epic/<short-slug> (e.g., epic/ai-admin-helper)  <-- Level 1 Epic branch
      │    ├── feat/<issue>-<short-slug>                  <-- Level 3 Task branch
      │    ├── fix/<issue>-<short-slug>                   <-- Level 3 Task branch
      │    └── docs/<issue>-<short-slug>                  <-- Level 3 Task branch
      └── chore/<issue>-<short-slug>                      <-- Standalone task (no epic)
```

- **Epic branch (Level 1):** Branch once from `develop` using **`epic/<short-slug>`** (e.g., `epic/ai-admin-helper`). All tasks under that epic integrate here first.
- **Sub-Epic (Level 2):** Tracking container only — does **not** get its own separate branch unless explicitly requested.
- **Task branch (Level 3):** Always branch from the **parent epic branch** (or from `develop` if the task is standalone with no parent epic). Use a clear prefix:
  - `feat/<issue>-<short-slug>` — new feature or enhancement
  - `fix/<issue>-<short-slug>` — bug fix
  - `docs/<issue>-<short-slug>` — documentation, FRD, HLD, or TDD
  - `chore/<issue>-<short-slug>` — tooling, CI, or agent config
- **Never commit directly to `main`** (and avoid committing task work directly to `develop` or the epic branch without a task branch).

---

## 2. Kanban Board & Issue State Invariants (Hard Rules)

Keep every GitHub issue and its Kanban card strictly in sync:

| Kanban Status | Required Issue State | Rule |
| :--- | :--- | :--- |
| **`Todo`** | `OPEN` | Initial state for newly created or unstarted issues. |
| **`In Progress`** | `OPEN` | Move the task card — and its parent sub-epic & epic cards if still in `Todo` — to **`In Progress`** *before* starting work. If blocked or waiting on user input, keep it `OPEN` in `In Progress` and post a brief status comment explaining what is awaited. |
| **`Done`** | **`CLOSED` (mandatory)** | **Never move a card to `Done` while its issue is still `OPEN`.** Close the issue first (`state: closed`), then immediately move the card to `Done` so closed issues never linger in `In Progress` or `Todo`. |

Additional state rules:
- **No premature closing:** Never close a leaf task while required `- [ ]` checklist items remain incomplete (unless the user explicitly approves deferring an item and you record it in the closing comment).
- **No premature parent rollup:** Never close a parent sub-epic or epic (or move it to `Done`) while any child sub-issue is still `OPEN`. Only roll up a parent to `CLOSED` + `Done` once every child sub-issue is closed and the parent's Definition of Done is met.

---

## 3. Task Execution & Completion Flow

### Starting a Task
1. Read the issue (`issue_read`), its `- [ ]` checklist, and its parent epic to identify the correct base branch.
2. Create the dedicated task branch from that base branch.
3. Move the task card — and its parent sub-epic / epic card if still in `Todo` — to **`In Progress`** on the Kanban board (`projects_write` → `update_project_items`).

### Tracking Progress
1. Work through every `- [ ]` item in the issue description.
2. Use conventional commit messages referencing the issue (e.g., `feat(ai-admin): add command classifier (#74)`).
3. If a task surfaces a new default or follow-up decision for a later issue, log it as a comment on that target issue rather than scattering unrelated edits across the current task.

### Completing & Rolling Up
1. Open a Pull Request targeting the **parent epic branch** (or `develop` for standalone tasks) with `Closes #<issue>` — do **not** push or merge without explicit user confirmation.
2. Post a concise summary comment on the issue (`add_issue_comment`) covering what was done and any follow-up notes.
3. Once merged or accepted, **first** close the issue (`issue_write` with `state: "closed"`, `state_reason: "completed"`), and **then** move its Kanban card to **`Done`** (`projects_write`).
4. **Parent Epic roll-up:** If this was the last open sub-issue under a sub-epic or epic and its Definition of Done is met, inform the user (and close the parent issue + move it to **`Done`** once confirmed).
