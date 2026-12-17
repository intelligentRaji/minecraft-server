---
name: project-issue-conventions
description: >-
  Project-specific conventions for authoring GitHub issues in
  intelligentRaji/minecraft-server: title naming formats for initiatives, epics,
  sub-epics, spikes, features, bugs, and doc tasks; hierarchy scheme and nesting
  rules; repository label combinations; concise body templates; and Project #2
  board defaults. When to use: whenever drafting, structuring, or creating
  GitHub issues for this repository. Don't use when: choosing Git branch names
  or PR targets, or updating Kanban board statuses during task execution.
---

# Project Issue Conventions (`minecraft-server`)

Repository-specific naming, hierarchy, labeling, and body templates for GitHub issues in `intelligentRaji/minecraft-server`.

---

## 1. Title Naming Formats

Use a consistent bracketed prefix so every issue is immediately scannable on the Kanban board and in `git log`:

| Issue Level / Type | Title Format | Example |
| :--- | :--- | :--- |
| **Level 0 — Initiative** | `[Initiative] <Feature / Effort Name>` | `[Initiative] AI Admin Helper` |
| **Level 1 — Milestone Epic** | `[M<N>] Milestone <N>: <Feature> — <Summary>` | `[M0] Milestone 0: AI Admin Helper — Technical Spikes & FRD` |
| **Level 1 — Standalone Epic** | `[Epic] <Feature>: <Summary>` | `[Epic] ModSync: Linux Cross-Distro Packaging` |
| **Level 2 — Sub-Epic** | `[M<N> / <Area>] <Workstream Title>` | `[M0 / Spikes] Technical Verification Spikes (NFR Section 6 Checks 1–17)` |
| **Level 3 — Technical Spike** | `[Spike <N>] <Topic> (Check <IDs>)` | `[Spike 3] Docker Script-Runner Air-Gap Isolation on WSL2 (Check 12)` |
| **Level 3 — Design / Spec Task** | `[FRD-<N>] <Topic>` / `[TDD-<N>] <Topic>` | `[FRD-1] Define /ai CLI Command Surface, Screens & Confirmation Copy` |
| **Level 3 — Feature Task** | `[Feature]: <Short imperative title>` *(or `[M<N>] <Title>`)* | `[Feature]: Add Brigadier command canonicalizer` |
| **Level 3 — Bug Fix** | `[Bug]: <Concise symptom or scope>` | `[Bug]: Prevent IP handle substitution in ban-ip reason` |
| **Level 3 — Chore / Infra** | `[Chore]: <Concise scope>` | `[Chore]: Extend builder/images.py for directory staging` |

---

## 2. Issue Hierarchy Scheme & Granularity Rules

```text
[Initiative] <Feature / Effort>                      <-- Level 0 (labels: initiative, <feature>)
 └── [M<N>] Milestone <N>: <Feature> — <Summary>     <-- Level 1 Epic (labels: epic, <feature>, m<N>-<slug>)
      └── [M<N> / <Area>] <Workstream Title>         <-- Level 2 Sub-Epic (labels: epic, <feature>, m<N>-<slug>, <type>)
           ├── [Spike <N>] <Topic> (Check <IDs>)     <-- Level 3 Leaf Task (labels: <feature>, m<N>-<slug>, spike)
           ├── [FRD-<N>] / [TDD-<N>] <Topic>         <-- Level 3 Leaf Task (labels: <feature>, m<N>-<slug>, documentation)
           ├── [Feature]: <Short imperative title>   <-- Level 3 Leaf Task (labels: <feature>, m<N>-<slug>, enhancement)
           ├── [Bug]: <Concise symptom or scope>     <-- Level 3 Leaf Task (labels: <feature>, m<N>-<slug>, bug)
           └── [Chore]: <Concise scope>              <-- Level 3 Leaf Task (labels: <feature>, m<N>-<slug>, ...)

Standalone (no Initiative):
 [Epic] <Feature>: <Summary>                         <-- Level 1 Standalone Epic
  └── [Feature] / [Bug] / [Chore]: ...               <-- Level 3 Leaf Task
```

- **Hierarchy:** **Initiative (Level 0, optional umbrella) → Epic (Level 1) → Sub-Epic (Level 2) → Leaf Task (Level 3)**. Use an Initiative issue for large multi-milestone efforts; keep execution nesting to **3 levels** below it (Epic → Sub-Epic → Task).
- **Prefer `- [ ]` checklists inside leaf tasks** over creating a 4th level of micro-issues, unless the user explicitly requests deeper nesting.
- **One deliverable per leaf task:** Each leaf task should represent one coherent PR, spike experiment, or spec deliverable.
- **Reserve `#<N>` for GitHub issues/PRs only:** Never write bare `#1`, `#12`, etc. for NFR checks, decisions, or numbered doc items — GitHub auto-links them to unrelated issues/PRs. Write `Check 12`, `Checks 1–17`, or `Decisions 1–12` instead (or wrap in backticks).

---

## 3. Repository Label Matrix

Apply labels from each relevant category:

| Category | Standard Labels | When to Apply |
| :--- | :--- | :--- |
| **Hierarchy** | `initiative`, `epic` | `initiative` for Level 0 Initiatives; `epic` for Level 1 Epics and Level 2 Sub-Epics |
| **Feature** | `ai-admin` *(add new feature labels as needed, e.g., `ai-guide`, `modsync`)* | Every issue belonging to that feature |
| **Milestone** | `m<N>-<short-slug>` *(e.g., `m0-spikes-and-frd`, `m1-shared-foundation`)* | Every issue belonging to a tracked milestone |
| **Type** | `spike`, `enhancement`, `bug`, `documentation`, `technical-debt`, `player-report` | Matches the primary nature of the issue (**exactly one** per issue) |

- **One Type (branch-determining) label per issue:** Never combine `spike` with `documentation`, `enhancement`, `bug`, or other Type labels on the same issue. Throwaway spike experiments carry `spike` only; spike-consolidation / findings doc tasks carry `documentation` only.

Examples:
- Milestone 0 Epic → `ai-admin`, `m0-spikes-and-frd`, `epic`
- Spike Sub-Epic → `ai-admin`, `m0-spikes-and-frd`, `spike`, `epic`
- Spike Leaf Task → `ai-admin`, `m0-spikes-and-frd`, `spike`
- Spike Consolidation / FRD Leaf Task → `ai-admin`, `m0-spikes-and-frd`, `documentation`

---

## 4. Issue Body Templates

Use the dedicated Markdown templates in [references/issue-templates.md](references/issue-templates.md):
- **Level 0:** Initiative
- **Level 1:** Milestone / Standalone Epic
- **Level 2:** Sub-Epic
- **Level 3:** Feature / Enhancement Task, Bug Fix, Technical Spike, Design / Doc Task, Chore / Infra Task

---

## 5. Project Board Defaults on Creation

- Add every newly created project issue to **GitHub Project #2 (`AI Powered Minecraft Servers`, owner `intelligentRaji`)**.
- Initialize its `Status` field to **`Todo`** immediately upon adding it to the board.
