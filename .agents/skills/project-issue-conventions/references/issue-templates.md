# Issue Body Templates (`minecraft-server`)

Copy-pasteable Markdown templates for every issue level and type in `intelligentRaji/minecraft-server`.

## Usage Tips
- **Replace all `<...>` placeholders** with concrete paths, check IDs, or verifiable outcomes.
- **Omit sections that don't apply** (e.g., `Out of Scope` or `Affected Areas` when obvious) rather than leaving empty headings or `N/A` filler.
- **Keep `- [ ]` items atomic and verifiable** — each item should map to an observable behavior, test, command output, or doc section.
- **Link context directly** — reference companion docs (`docs/dev/...`) and parent/related GitHub issues (`#<N>`). Never use bare `#<N>` for non-GitHub numbers (like NFR checks or open decisions) — write `Check 12` / `Decisions 1–12` so GitHub does not auto-link unrelated issues.

---

## 0. Initiative (Level 0 — Top-Level Umbrella)

```markdown
## Overview
<2–4 sentences describing what this initiative is about, the problem it solves, and who benefits from it.>

## Goals & Non-Goals
- **Goals:**
  - <High-level outcome 1>
  - <High-level outcome 2>
- **Non-Goals / Out of Scope:**
  - <Explicit boundary or deferred capability>

## Key Documents & Specs
- **Plan / Roadmap:** `docs/dev/<feature>_plan.md`
- **High-Level Design (HLD):** `docs/dev/<feature>_hld.md`
- **Non-Functional Requirements (NFR):** `docs/dev/<feature>_nfr.md`
- **Functional Requirements (FRD):** `docs/dev/<feature>_frd.md` *(if applicable)*
- **Technical Design Docs (TDD):** `docs/dev/<component>_tdd.md` *(if applicable)*
- **Spike Findings:** `docs/dev/<feature>_spikes.md` *(if applicable)*
- **User Guide / Runbook:** `docs/<path>.md` *(if applicable)*

## Tracking & Integration
- **Integration Branch:** `initiative/<short-slug>` *(branched from `develop`)*
- **Feature Label:** `<feature-label>`
- **Related Initiatives / Dependencies:** <Links to related `#<N>` issues or companion systems, if any>

## Milestones
1. `#<N>` — **[M0]** <Milestone 0 summary>
2. `#<N>` — **[M1]** <Milestone 1 summary>
3. `#<N>` — **[M2]** <Milestone 2 summary>

## Success Criteria (Definition of Done)
- [ ] All planned milestones are completed, merged, and verified
- [ ] <Initiative-level quality, security, or operational exit criterion>
```

---

## 1. Milestone / Standalone Epic (Level 1)

```markdown
## Goal
<1–2 sentences describing the concrete milestone or epic outcome.>

## Scope
- **In Scope:** <Key deliverables, components, or capabilities included>
- **Out of Scope:** <Explicit deferrals to later milestones, if any>

## Reference Docs
- `docs/dev/<relevant_doc>.md`

## Tracking & Integration
- **Parent Initiative:** `#<N>` *(omit if standalone epic)*
- **Integration Branch:** `epic/<short-slug>` *(branched from parent `initiative/*`, or `develop` if standalone)*

## Workstreams / Execution Order
1. <Sub-epic or phase 1 — e.g., `#<N>` Technical Spikes>
2. <Sub-epic or phase 2 — e.g., `#<N>` FRD / Design>
3. <Sub-epic or phase 3 — e.g., `#<N>` Implementation & E2E>

## Definition of Done
- [ ] <Verifiable milestone-level exit criterion 1>
- [ ] <Verifiable milestone-level exit criterion 2>
```

---

## 2. Sub-Epic (Level 2)

```markdown
## Goal
<1–2 sentences describing the concrete outcome of this workstream under parent epic `#<epic>`.>

## Reference Docs
- `docs/dev/<relevant_doc>.md` (<relevant sections>)

## Tracking & Integration
- **Parent Epic:** `#<epic>`
- **Integration Branch:** `sub-epic/<issue>-<short-slug>` *(branched from parent `epic/*`)*

## Execution Order / Dependencies
- <Ordering constraint, dependency on another sub-epic `#<N>`, or note if child tasks are parallelizable>

## Definition of Done
- [ ] <All child tasks completed and verified>
- [ ] <Workstream-level artifact or exit criterion>
```

---

## 3. Feature / Enhancement Task (Level 3)

```markdown
## Summary
<1–2 sentences describing the behavior or capability to add, plus FRD/TDD/HLD section references if applicable.>

## Requirements / Checklist
- [ ] <Concrete behavioral or interface requirement 1>
- [ ] <Concrete behavioral or interface requirement 2>
- [ ] <Unit / integration tests covering happy path and key edge cases>

## Affected Areas
- `<path/or/module>` *(omit if already obvious from Summary)*

## Deliverable
<Exact PR, module/command behavior, or verified output expected.>
```

---

## 4. Bug Fix (Level 3)

```markdown
## Symptom
<1–2 sentences describing the broken behavior and where it occurs (env, component, command, or log excerpt).>

## Reproduction
1. <Step 1>
2. <Step 2>
- **Observed:** <Actual result or error>
- **Expected:** <Correct behavior>

## Acceptance Criteria
- [ ] <Root cause fixed without regressing related behavior>
- [ ] <Regression test added covering the failure case>
- [ ] <Verified locally via `<command or test>`>
```

---

## 5. Technical Spike (Level 3)

```markdown
## Context & Check Refs
<1–2 sentences on the technical assumption or risk being verified. Cite NFR/HLD check IDs (e.g., NFR Section 6 Check 12, HLD Section 4.2).>

## Questions / Hypotheses to Prove
- <Question or hypothesis 1 that must be empirically answered>
- <Question or hypothesis 2>

## Verification Checklist
- [ ] <Concrete experiment / check 1 with measurable pass/fail criterion>
- [ ] <Concrete experiment / check 2 with measurable pass/fail criterion>
- [ ] <Empirical findings (pass/fail, observed outputs, gotchas, decisions) recorded>

## POC & Deliverable
- **Goal:** Learn and de-risk (never ship throwaway POC code).
- **POC Location:** <Existing tracked module on throwaway `spike/<issue>-<short-slug>` branch (never merged), or `spikes/spike<N>-<short-slug>/`>
- **Deliverable:** Structured Findings & Decisions comment on this issue *(plus follow-up defaults logged on target FRD/TDD issues; open a `docs/<issue>-<short-slug>` PR into `docs/dev/<feature>_spikes.md` when consolidating, standalone, or adding an intentional repo artifact)*
```

---

## 6. Design / Doc Task (Level 3)

```markdown
## Scope
<1–2 sentences stating which spec, design doc, or guide is being authored or updated (FRD, TDD, HLD, runbook) and which decisions/sections it owns.>

## Inputs & References
- `docs/dev/<upstream_doc>.md` *(e.g., NFR, HLD, or spike findings)*
- <Related issues `#<N>` whose findings or open questions feed into this doc>

## Checklist
- [ ] <Required section or decision 1>
- [ ] <Required section or decision 2>
- [ ] <Open questions resolved or explicitly tracked as follow-ups>

## Deliverable
- New or updated doc at `<docs/.../file.md>`, consistent with companion specs.
```

---

## 7. Chore / Infra Task (Level 3)

```markdown
## Scope
<1–2 sentences explaining the tooling, CI, build, packaging, or maintenance change and why it is needed.>

## Checklist
- [ ] <Concrete change 1>
- [ ] <Concrete change 2>
- [ ] <Verification check — e.g., lint/build/CI command passes>

## Verification / Deliverable
<Exact command(s), workflow check, or artifact confirming the change works without breaking existing flows.>
```
