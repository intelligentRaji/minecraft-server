# Mod Vertical Slice Specification (`server/mods/<slug>/`)

Authoritative Layer 1 and Layer 2 contract for onboarding, maintaining, and auditing a Minecraft Forge 1.20.1 mod slice under `server/mods/<slug>/` via `minecraft-harness-factory`.

---

## 1. Research Inputs & Environment Boundaries (Stage 1: `architect`)
1. Inspect all files belonging to `<slug>` inside `deploy/local/data/config/` and `deploy/local/data/world/serverconfig/` (ensure `<slug>` has booted at least once on `mc-forge-local`).
2. Check `.agents/plugins/minecraft-ops/rules/minecraft-server-operations.md` for any server-wide invariants applicable to `<slug>`.
3. **Hard Boundary:** Never edit `deploy/prod/` and never read `deploy/prod/.env`, `deploy/local/.env`, or any `.env` secret file.
4. Classify every discovered file and top-level key into **three tiers**:
   - **Tier 1 — Pure Static Configuration:** Admin-controlled settings safe for atomic 1:1 file replacement (`os.replace()`) on container start.
   - **Tier 2 — Mixed Static Config + Runtime State:** Files combining static settings with live server-mutated state (per-player UUID maps, active timers, in-game placed objects/coordinates). Store **only** static keys in `server/mods/<slug>/configs/` and preserve live runtime keys in `data/` via atomic key-level merge in `sync.py`.
   - **Tier 3 — Excluded Runtime State & Secrets:** Databases (`*.db`, `*.sqlite`), caches, downloaded libraries, player locations/inventories, world coordinates, logs, or credentials/tokens/passwords/webhooks/API keys/private keys. Never copy to `configs/` and never touch in `sync.py`.

---

## 2. Layer 1 — Non-AI Mod Bridge (`configs/`, `schema.py`, `sync.py`, `test_sync.py`)

### Deliverables (Stage 3: `implementer`)
- **Strict Boundary:** Create/edit **only** Layer 1 files (`server/mods/<slug>/configs/`, `server/mods/<slug>/schema.py`, `server/mods/<slug>/sync.py`, `server/mods/<slug>/test_sync.py`, and reusable helpers promoted to `server/mods/_bridge/` if applicable). Never create or modify `AGENTS.md`, `.agents/`, `SKILL.md`, `deploy/prod/`, or `.env`.
1. **`server/mods/<slug>/configs/`:**
   - Seed sanitized static files and stripped mixed files according to the approved 3-tier classification.
   - Zero symlinks, zero forbidden runtime/archive suffixes (`*.jar`, `*.db`, `*.sqlite`, `*.log`, `*.gz`, `*.zip`, `*.tar`, `*.tgz`, `*.bak`, `*.tmp`, `*.lock`), and zero secrets/credentials.
2. **`server/mods/<slug>/schema.py`:**
   - Declare strict **Pydantic v2** schemas inheriting from `StrictModConfigModel` (`ConfigDict(extra="forbid", strict=True)`) in `server/mods/_bridge/`.
   - Reuse shared bridge types (`ResourceLocation`, `NonEmptyStr`, `FiniteNumber`) and `Field` bounds (`ge`, `le`, `alias` for TOML section names with spaces), plus `@field_validator` / `@model_validator` with self-explanatory `ValueError` rationales for domain invariants.
3. **`server/mods/<slug>/sync.py`:**
   - Resolves paths deterministically via `resolve_data_dir` from `server/mods/_bridge/` (no upward repo-root walking):
     ```python
     MOD_DIR = Path(__file__).resolve().parent
     MODS_DIR = MOD_DIR.parent
     REPO_ROOT = MODS_DIR.parent
     CONFIGS_DIR = MOD_DIR / "configs"
     DATA_DIR = resolve_data_dir(REPO_ROOT)
     ```
   - Imports its schema via package-qualified `from <slug>.schema import ...` (never bare `from schema import ...`, to prevent `sys.modules["schema"]` collisions when running all per-mod tests in one process).
   - Reuses `server/mods/_bridge/` (`validate_static_configs` accepting `type[BaseModel]` validators directly, `validate_pydantic_model`, `apply_static_files`, `scan_mapping_for_secrets`, `scan_text_for_secrets`, `atomic_write_bytes`, `run_sync_cli`). Promote general helpers to `server/mods/_bridge/` (with unit tests in `server/mods/_bridge/tests/`) rather than duplicating boilerplate, while keeping `_bridge/` free of mod-specific business logic.
   - Performs pre-flight validation (exact sections/keys, strict types/ranges/enums, forbidden files/keys, secret scan) **before** touching `data/`.
   - **Self-Explanatory Error Messages:** Embed the architectural *why* directly in raised `ValueError` messages rather than relying on code comments.
   - Writes atomically via `os.replace()` preserving existing file mode and UID/GID; uses atomic key-level merge for Tier 2 mixed files.
4. **`server/mods/<slug>/test_sync.py`:**
   - Isolated `unittest` suite using `tempfile.TemporaryDirectory` (never mutates live `deploy/local/data/`).
   - Must verify: (a) committed `configs/` pass `validate_configs()`, (b) static file placement, permission preservation, and idempotency on second run, (c) Tier 2 mixed-file runtime key preservation, (d) `--dry-run` leaves target directory untouched, and (e) every invariant violation, forbidden file, and secret guard raises `ValueError` with explanatory rationale.

### Layer 1 Verification Commands & Audit Checklist (Stage 4: `reviewer`)
- Run:
  - `uv --directory server run --no-sync python -m unittest mods/<slug>/test_sync.py -v`
  - `uv --directory server run --no-sync python mods/<slug>/sync.py --dry-run`
  - `uv run --no-sync ruff check server/mods/<slug>` and `uv run --no-sync pyright server/mods/<slug>`
- Audit:
  1. **Security & Runtime State Isolation:** Zero secrets/credentials, zero databases/caches/runtime state in `configs/`, pre-flight secret + forbidden-entry guards, atomic `os.replace()` with mode/UID/GID preservation, self-explanatory `ValueError` messages.
  2. **Configuration Completeness:** Cross-check `deploy/local/data/config/` and `deploy/local/data/world/serverconfig/` against `configs/` and `sync.py` (`STATIC_FILES`, mixed-file merge mappings, `FORBIDDEN_NAMES`) so no static files/keys were omitted and all runtime keys are preserved.
  3. **Bridge Conventions & Layer Boundary:** Reuses `server/mods/_bridge/`, resolves `DATA_DIR` cleanly, and touched zero AI harness files (`AGENTS.md`, `.agents/`, `SKILL.md`), `deploy/prod/`, or `.env`.
  4. **Tests & Idempotency:** All tests pass and second apply produces `0 changed`.

---

## 3. Layer 2 — AI Harness (`AGENTS.md` + `.agents/skills/<slug>-config/SKILL.md`)

### Deliverables (Stage 5: `implementer`)
- **Strict Boundary:** Author **only** `server/mods/<slug>/AGENTS.md` and `server/mods/<slug>/.agents/skills/<slug>-config/SKILL.md`. Never modify Layer 1 files (`configs/`, `sync.py`, `test_sync.py`), never place `.py`/`.sh` scripts inside `.agents/`, and never create or register a root `.agents/skills.json`.
1. **`server/mods/<slug>/AGENTS.md` (at mod root, never inside `.agents/`):**
   - Concisely defines configuration scope (`server/mods/<slug>/configs/`), every required mod invariant, and every security/exclusion rule (excluded secret/credential files & keys, excluded runtime state directories/keys, and security-critical config invariants).
2. **`server/mods/<slug>/.agents/skills/<slug>-config/SKILL.md`:**
   - Starts with valid YAML frontmatter (`name: <slug>-config` and a clear `description`).
   - Skill names allow only lowercase letters, numbers, and hyphens: replace every `_` in `<slug>` with `-` in the skill folder name and `name:` (e.g. slug `ends_delight` → `ends-delight-config`).
   - Provides clear, accurate domain guidance: file overview, exact schema/format conventions, valid types/ranges/enums, placeholders/formatting syntax, tuning guidance, reload/restart behavior, and mandatory invariants.
3. **Pure Mod Domain Hygiene (No Sync or Meta-Architecture Leak):**
   - Never mention `sync.py`, syncing `data/` with the repo, "Mod Bridge", "AI Harness", or "two-layer architecture".
   - Always use repo-relative paths (`server/mods/<slug>/...`, never bare `mods/<slug>/...`), relative Markdown links (never absolute host paths like `file:///home/...`), and environment-agnostic restart guidance ("restart the server", never hardcoding `mc-forge-server`).

### Layer 2 Audit Checklist (Stage 6: `reviewer`)
1. **Placement & Hygiene:** `AGENTS.md` at `server/mods/<slug>/AGENTS.md`; zero scripts inside `.agents/`; no root `.agents/skills.json`; zero Layer 1 files modified.
2. **Pure Domain Content:** Zero mentions of `sync.py`, manual syncing, or meta-architecture terms; exact `server/mods/<slug>/...` paths; environment-agnostic restart guidance.
3. **Security & Invariant Coverage:** Cross-check `server/mods/<slug>/sync.py`, `configs/`, and `minecraft-server-operations.md` to confirm **every** security rule, excluded secret/runtime file/key, and invariant is documented in `AGENTS.md`.
4. **Instruction Clarity & Accuracy:** Valid frontmatter (`name: <slug>-config`), exact schema/types/ranges matching `configs/`, zero contradictions or vague guidance.
