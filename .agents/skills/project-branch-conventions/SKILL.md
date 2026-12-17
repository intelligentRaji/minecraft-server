---
name: project-branch-conventions
description: >-
  Project-specific Git branching conventions for intelligentRaji/minecraft-server:
  branch hierarchy (main -> develop -> initiative -> epic -> sub-epic -> task),
  naming prefixes and kebab-case rules, parent-branch bootstrap, PR targeting,
  commit format, and branch-protection rules. When to use: whenever creating
  branches, opening PRs, or checking base/target branches. Don't use when:
  authoring GitHub issue titles/templates or updating Kanban board status.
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
      └── feat|fix|docs|chore/[<issue>-]<short-slug>                       <-- Standalone or ad-hoc task
```

---

## 2. Branch Naming & PR Targeting

All `<short-slug>` segments must be **lowercase kebab-case** (`[a-z0-9-]+`, enforced by `.github/workflows/conventions.yml`). Include `<issue>-` for all tracked GitHub issues; omit it for ad-hoc untracked changes branched off `develop`.

| Level / Type | Branch Pattern | Branched From | PR Target |
| :--- | :--- | :--- | :--- |
| **Release** | `develop` | — | `main` |
| **Initiative (Level 0)** | `initiative/<short-slug>` | `develop` | `develop` |
| **Epic (Level 1)** | `epic/<short-slug>` | Parent `initiative/*` *(or `develop` if standalone)* | Same parent branch |
| **Sub-Epic (Level 2)** | `sub-epic/<issue>-<short-slug>` | Parent `epic/*` | Parent `epic/*` |
| **Feature Task (Level 3)** | `feat/[<issue>-]<short-slug>` | Parent `sub-epic/*` *(or `epic/*`, or `develop` if standalone/ad-hoc)* | Same parent branch |
| **Bug Fix (Level 3)** | `fix/[<issue>-]<short-slug>` | Parent `sub-epic/*` *(or `epic/*`, or `develop` if standalone/ad-hoc)* | Same parent branch |
| **Docs / Spec (Level 3)** | `docs/[<issue>-]<short-slug>` | Parent `sub-epic/*` *(or `epic/*`, or `develop` if standalone/ad-hoc)* | Same parent branch |
| **Chore / Infra (Level 3)** | `chore/[<issue>-]<short-slug>` | Parent `sub-epic/*` *(or `epic/*`, or `develop` if standalone/ad-hoc)* | Same parent branch |
| **Technical Spike (Level 3)** | `spike/<issue>-<short-slug>` | Parent `sub-epic/*` *(or `epic/*`, `initiative/*`, or `develop`)* | **Never merged** *(findings go in the spike issue comment, and via `docs/<issue>-<short-slug>` PR when consolidating, standalone, or adding an artifact; see `spike-execution`)* |

- **Bootstrapping missing parent branches:** When starting the first task under a new Initiative, Epic, or Sub-Epic whose integration branch does not exist yet, create the missing parent branch(es) from their parent first (`develop` → `initiative/*` → `epic/*` → `sub-epic/*`), then create the task branch from it (ask before pushing).

---

## 3. Hard Rules & Commit Conventions

- **Never commit directly to `main` or `develop`:** Both branches are protected by GitHub repository rulesets (`develop` enforces Pull Requests and blocks direct pushes).
- **Respect parent integration branches:** Avoid committing task work directly to an `initiative/*`, `epic/*`, or `sub-epic/*` branch without a dedicated task branch.
- **Spike branches are never merged:** `spike/<issue>-<short-slug>` holds throwaway POC code only (PRs from `spike/*` are rejected by `.github/workflows/conventions.yml`). Record findings in the spike issue comment, and merge repo docs/artifacts only via a clean `docs/<issue>-<short-slug>` PR.
- **Conventional commits:** Follow `.commitlintrc.json` (`<type>(<scope>): <summary>`). For tracked issues, reference the issue number (e.g., `feat(ai-admin): add command classifier (#74)`).
- **PR confirmation:** For tracked issues, include `Closes #<issue>` in the task PR description. Do **not** push or merge without explicit user confirmation.
