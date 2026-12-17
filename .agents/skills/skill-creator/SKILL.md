---
name: skill-creator
description: >-
  Project-specific rules for creating, updating, and removing workspace skills
  in intelligentRaji/minecraft-server, including .claude/skills/ symlinking and
  metadata description standards. When to use: whenever authoring, renaming,
  splitting, or deleting a workspace or plugin skill under .agents/skills/ or
  .agents/plugins/*/skills/. Don't use when: managing global user-level skills
  outside this repo, or onboarding/editing per-mod or per-datapack harnesses.
---

# Project Skill Creator (`minecraft-server`)

Project-specific rules for skills in `intelligentRaji/minecraft-server` (in addition to Antigravity's built-in skill structure guidelines).

---

## 1. Canonical Location & `.claude/skills/` Symlink (Mandatory)

- **Canonical source:** Author skills under:
  - `.agents/skills/<skill-name>/SKILL.md` — workspace-wide conventions, workflows, CI/testing
  - `.agents/plugins/<plugin>/skills/<skill-name>/SKILL.md` — plugin-scoped domain skills (`minecraft-dev`, `minecraft-ops`, `mc-python`, `mc-java`, `obsidian-docs`)
- **Mirror in `.claude/skills/` via portable symlink (run from project root):** Every workspace and plugin skill **must** be symlinked into `.claude/skills/<skill-name>` using `ln -sr` with project-root paths (which automatically creates portable relative symlinks) so Claude Code and Antigravity share the exact same skills:
  ```bash
  # Workspace skill (from repo root)
  ln -sr .agents/skills/<skill-name> .claude/skills/<skill-name>

  # Plugin skill (from repo root)
  ln -sr .agents/plugins/<plugin>/skills/<skill-name> .claude/skills/<skill-name>
  ```
- **Clean up on rename/delete:** Whenever a skill is renamed, moved, or deleted, update or remove its `.claude/skills/<skill-name>` symlink so no broken symlinks remain.

---

## 2. Frontmatter `description` Standard (Mandatory)

Every skill's YAML frontmatter `description` **must** include both **`When to use:`** and **`Don't use when:`** clauses, and **must not reference other skills by name** (describe boundaries by task or domain so descriptions stay decoupled):

```yaml
---
name: <kebab-case-name>
description: >-
  <1-sentence summary of what the skill covers.>
  When to use: <concrete triggers and scenarios>.
  Don't use when: <explicit task/domain exclusions without naming other skills>.
---
```

---

## 3. Project Boundaries & Deduplication

- **Always-on rules vs. skills:** Universal hard guardrails belong in root `AGENTS.md` (already symlinked at `.claude/CLAUDE.md`), not in an on-demand skill.
- **One source of truth:** Never duplicate rules across skills; own a rule in one skill and cross-reference it from others.
- **Single-domain scripts:** Never import Python functions across different skills; hand off by referencing the target skill by name.

---

## 4. Pre-Completion Checklist

- [ ] Canonical skill exists under `.agents/skills/<name>/` or `.agents/plugins/<plugin>/skills/<name>/`.
- [ ] Relative symlink exists at `.claude/skills/<name>` and resolves cleanly (`ls -la .claude/skills/<name>`).
- [ ] Frontmatter `description` contains both **`When to use:`** and **`Don't use when:`**.
- [ ] No broken symlinks remain in `.claude/skills/` and no rules are duplicated across sibling skills.
