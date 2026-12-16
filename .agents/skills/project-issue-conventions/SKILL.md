---
name: project-issue-conventions
description: >-
  Project-specific conventions for authoring GitHub issues in
  intelligentRaji/minecraft-server: title naming formats for epics, sub-epics,
  spikes, features, bugs, and doc tasks; 3-level nesting rules; repository
  label combinations; concise body templates; and Project #2 board defaults.
  Activate whenever drafting or creating issues for this repository.
---

# Project Issue Conventions (`minecraft-server`)

Repository-specific naming, hierarchy, labeling, and body templates for GitHub issues in `intelligentRaji/minecraft-server`.

---

## 1. Title Naming Formats

Use a consistent bracketed prefix so every issue is immediately scannable on the Kanban board and in `git log`:

| Issue Level / Type | Title Format | Example |
| :--- | :--- | :--- |
| **Level 1 — Milestone Epic** | `[M<N>] Milestone <N>: <Feature> — <Summary>` | `[M0] Milestone 0: AI Admin Helper — Technical Spikes & FRD` |
| **Level 1 — Standalone Epic** | `[Epic] <Feature>: <Summary>` | `[Epic] ModSync: Linux Cross-Distro Packaging` |
| **Level 2 — Sub-Epic** | `[M<N> / <Area>] <Workstream Title>` | `[M0 / Spikes] Technical Verification Spikes (NFR Section 6 #1–#17)` |
| **Level 3 — Technical Spike** | `[Spike <N>] <Topic> (<Check #s>)` | `[Spike 3] Docker Script-Runner Air-Gap Isolation on WSL2 (#12)` |
| **Level 3 — Design / Spec Task** | `[FRD-<N>] <Topic>` / `[TDD-<N>] <Topic>` | `[FRD-1] Define /ai CLI Command Surface, Screens & Confirmation Copy` |
| **Level 3 — Feature Task** | `[Feature]: <Short imperative title>` *(or `[M<N>] <Title>`)* | `[Feature]: Add Brigadier command canonicalizer` |
| **Level 3 — Bug Fix** | `[Bug]: <Concise symptom or scope>` | `[Bug]: Prevent IP handle substitution in ban-ip reason` |
| **Level 3 — Chore / Infra** | `[Chore]: <Concise scope>` | `[Chore]: Extend builder/images.py for directory staging` |

---

## 2. Nesting & Granularity Rules

- **Max 3 levels** via `parent_issue_number`: **Epic (Level 1) → Sub-Epic (Level 2) → Leaf Task (Level 3)**.
- **Prefer `- [ ]` checklists inside leaf tasks** over creating a 4th level of micro-issues, unless the user explicitly requests deeper nesting.
- **One deliverable per leaf task:** Each leaf task should represent one coherent PR, spike experiment, or spec deliverable.

---

## 3. Repository Label Matrix

Apply labels from each relevant category:

| Category | Standard Labels | When to Apply |
| :--- | :--- | :--- |
| **Hierarchy** | `epic` | All Level 1 Epics and Level 2 Sub-Epics |
| **Feature** | `ai-admin` *(add new feature labels as needed, e.g., `ai-guide`, `modsync`)* | Every issue belonging to that feature |
| **Milestone** | `milestone-0`, `milestone-1`, ... | Every issue belonging to a tracked milestone |
| **Type** | `spike`, `enhancement`, `bug`, `documentation`, `technical-debt`, `player-report` | Matches the primary nature of the issue |

Examples:
- Milestone 0 Epic → `ai-admin`, `milestone-0`, `epic`
- Spike Sub-Epic → `ai-admin`, `milestone-0`, `spike`, `epic`
- Spike Leaf Task → `ai-admin`, `milestone-0`, `spike`
- FRD Leaf Task → `ai-admin`, `milestone-0`, `documentation`

---

## 4. Issue Body Templates

Use the dedicated Markdown templates in [references/issue-templates.md](references/issue-templates.md):
- **Level 1:** Milestone / Standalone Epic
- **Level 2:** Sub-Epic
- **Level 3:** Feature / Enhancement Task, Bug Fix, Technical Spike, Design / Doc Task, Chore / Infra Task

---

## 5. Project Board Defaults on Creation

- Add every newly created project issue to **GitHub Project #2 (`AI Powered Minecraft Servers`, owner `intelligentRaji`)**.
- Initialize its `Status` field to **`Todo`** immediately upon adding it to the board.
