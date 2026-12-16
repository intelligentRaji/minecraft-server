---
name: project-branch-conventions
description: >-
  Project-specific Git branching conventions for intelligentRaji/minecraft-server:
  branch hierarchy (main -> develop -> initiative -> epic -> sub-epic -> task),
  naming prefixes, PR targeting, and branch-protection rules. When to use:
  whenever creating branches, opening PRs, or checking base/target branches.
  Don't use when: authoring GitHub issue titles/templates (use
  project-issue-conventions) or updating Kanban board status (use
  github-task-workflow).
---

# Project Branch Conventions (`minecraft-server`)

Repository-specific Git branching hierarchy, naming formats, PR targets, and protection rules for `intelligentRaji/minecraft-server`. *(For issue naming and templates, see `project-issue-conventions`; for Kanban board invariants and task execution flow, see `github-task-workflow`.)*

---

## 1. Branch Hierarchy Scheme

```text
main (production releases only — protected)
 └── develop (default integration branch — PRs required, no direct push)
      ├── initiative/<short-slug> (e.g., initiative/ai-admin-helper)       <-- Level 0 Initiative branch
      │    └── epic/<short-slug> (e.g., epic/m0-spikes-and-frd)            <-- Level 1 Epic branch
      │         └── sub-epic/<issue>-<short-slug> (e.g., sub-epic/65-m0)   <-- Level 2 Sub-Epic branch
      │              ├── feat/<issue>-<short-slug>                         <-- Level 3 Task branch
      │              ├── fix/<issue>-<short-slug>                          <-- Level 3 Task branch
      │              ├── docs/<issue>-<short-slug>                         <-- Level 3 Task branch
      │              ├── chore/<issue>-<short-slug>                        <-- Level 3 Task branch
      │              └── spike/<issue>-<short-slug>                        <-- Throwaway spike (never merged)
      ├── epic/<short-slug> (e.g., epic/modsync-linux)                     <-- Standalone Epic (no initiative)
      └── chore/<issue>-<short-slug>                                       <-- Standalone task (no epic)
```

---

## 2. Branch Naming & PR Targeting

| Level / Type | Branch Pattern | Branched From | PR Target |
| :--- | :--- | :--- | :--- |
| **Initiative (Level 0)** | `initiative/<short-slug>` | `develop` | `develop` |
| **Epic (Level 1)** | `epic/<short-slug>` | Parent `initiative/*` *(or `develop` if standalone)* | Same parent branch |
| **Sub-Epic (Level 2)** | `sub-epic/<issue>-<short-slug>` | Parent `epic/*` | Parent `epic/*` |
| **Feature Task (Level 3)** | `feat/<issue>-<short-slug>` | Parent `sub-epic/*` *(or `epic/*`, or `develop` if standalone)* | Same parent branch |
| **Bug Fix (Level 3)** | `fix/<issue>-<short-slug>` | Parent `sub-epic/*` *(or `epic/*`, or `develop` if standalone)* | Same parent branch |
| **Docs / Spec (Level 3)** | `docs/<issue>-<short-slug>` | Parent `sub-epic/*` *(or `epic/*`, or `develop` if standalone)* | Same parent branch |
| **Chore / Infra (Level 3)** | `chore/<issue>-<short-slug>` | Parent `sub-epic/*` *(or `epic/*`, or `develop` if standalone)* | Same parent branch |
| **Technical Spike (Level 3)** | `spike/<issue>-<short-slug>` | Active integration branch | **Never merged** *(see `spike-execution`)* |

---

## 3. Hard Rules & Commit Conventions

- **Never commit directly to `main` or `develop`:** Both branches are protected by GitHub repository rulesets (`develop` enforces Pull Requests and blocks direct pushes).
- **Respect parent integration branches:** Avoid committing task work directly to an `initiative/*`, `epic/*`, or `sub-epic/*` branch without a dedicated task branch.
- **Conventional commits:** Reference the tracked issue in commit messages (e.g., `feat(ai-admin): add command classifier (#74)`).
- **PR confirmation:** Always include `Closes #<issue>` in task PRs, and do **not** push or merge without explicit user confirmation.
