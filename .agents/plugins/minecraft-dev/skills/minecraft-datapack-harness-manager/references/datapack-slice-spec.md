# Datapack Vertical Slice Specification (`server/datapacks/<slug>/`)

Authoritative Layer 1 and Layer 2 contract for onboarding, maintaining, and auditing a Minecraft Forge 1.20.1 datapack slice under `server/datapacks/<slug>/` via `minecraft-harness-factory`.

---

## 1. Research Inputs & Mode Selection (Stage 1: `architect`)
1. Inspect target vanilla/mod datapack schemas (from mod JARs in `deploy/local/modpack/`, prototypes in `deploy/local/data/world/datapacks/`, or existing `server/datapacks/<slug>/` files).
2. **Hard Boundary:** Never edit `deploy/prod/` and never read `deploy/prod/.env`, `deploy/local/.env`, or any `.env` secret file.
3. **Mode Selection Rule — Default to Mode A (`static`):**
   - **Mode A (`static`, default):** Commit raw Minecraft files directly under `server/datapacks/<slug>/pack/` (`pack.mcmeta` + `data/<namespace>/**/*.json` and optional `.mcfunction`) and validate them with pure Pydantic v2 models in `schema.py` (zero Python JSON-building code). Use this for all normal datapacks (custom dimensions, recipes, tags, loot tables, advancements, and single/small worldgen overrides).
   - **Mode B (`compiled`, exception only):** Store concise declarative parameters in `config.toml`, validate with Pydantic v2, deterministically compile `pack.mcmeta` + `data/<namespace>/**/*.json` in memory, and validate the rendered output with Pydantic v2 before placement. Use **only** when explicitly requested by the user or when generating many repetitive JSON files from one shared template (e.g., dozens of cross-mod recipes, bulk recipe disabling, or shared loot-table injections).
4. Define `manifest.toml` metadata (`slug`, `description`, `pack_format = 15`, `mode`, `required_mods` excluding `"minecraft"`, and truthful `reload_scope` ∈ `{"reload", "restart", "restart_new_chunks"}`), all Pydantic v2 invariants, and excluded files.

---

## 2. Layer 1 — Non-AI Pydantic v2 Datapack Bridge (`manifest.toml`, `pack/` or `config.toml`, `schema.py`, `sync.py`, `test_sync.py`)

### Deliverables (Stage 3: `implementer`)
- **Strict Boundary:** Create/edit **only** Layer 1 files (`manifest.toml`, `pack/` or `config.toml`, `schema.py`, `sync.py`, `test_sync.py`, and reusable helpers promoted to `server/datapacks/_bridge/` if applicable). Never create or modify `AGENTS.md`, `.agents/`, `SKILL.md`, `deploy/prod/`, or `.env`.
- **Pure Declarative Configs Only:** Never store user-editable configuration inside executable `.py` files.
1. **`server/datapacks/<slug>/manifest.toml`:**
   - Declares `slug` (matching directory name), non-empty `description`, `pack_format = 15`, `mode` (`"static"` or `"compiled"`), `required_mods` (lowercase Forge mod IDs, excluding `"minecraft"`), and `reload_scope` (`"reload"`, `"restart"`, or `"restart_new_chunks"`).
2. **Declarative Source (`pack/` for Mode A `static` [default], `config.toml` for Mode B `compiled`):**
   - Strictly lowercase paths inside `pack/data/<namespace>/...` (`[a-z0-9_./-]`).
   - Zero symlinks, zero forbidden runtime/archive suffixes (`*.jar`, `*.db`, `*.sqlite`, `*.log`, `*.gz`, `*.zip`, `*.tar`, `*.tgz`, `*.bak`, `*.tmp`, `*.lock`), and zero secrets/credentials.
3. **`server/datapacks/<slug>/schema.py`:**
   - Starts with `from __future__ import annotations`.
   - Defines strict Pydantic v2 models (`ConfigDict(extra="forbid", strict=True)`), reusing `ResourceLocation` and base models from `server/datapacks/_bridge/`.
   - Calls `Model.model_rebuild()` on any recursive models.
   - Embeds self-explanatory architectural rationales directly inside raised `ValueError` messages.
4. **`server/datapacks/<slug>/sync.py`:**
   - Reuses `server/datapacks/_bridge/` (`validate_static_datapack` for Mode A; `load_manifest`, `load_toml_config`, `render_canonical_json`, `validate_rendered_datapack` for Mode B; plus `resolve_data_dir`, `resolve_world_datapacks_dir`, `sync_datapack_directory`, `run_datapack_sync_cli`).
   - Validates both input files and Minecraft JSON payloads (`pack.mcmeta`, lowercase `data/<ns>/...`, Pydantic JSON models, secret scan).
   - Performs atomic `os.replace()` placement preserving mode & UID/GID plus intra-pack stale-file pruning into `data/world/datapacks/<slug>/` without touching sibling datapacks.
5. **`server/datapacks/<slug>/test_sync.py`:**
   - Isolated `unittest` suite using `tempfile.TemporaryDirectory` (never mutates live `deploy/local/data/`).
   - Must verify: (a) committed slice validates cleanly with `pack_format == 15`, (b) Pydantic rejection of out-of-range values, wrong types, extra keys, uppercase `ResourceLocation`/paths, and broken invariants, (c) secret guard rejection, (d) `--dry-run` leaves target untouched, and (e) apply, idempotency (`0 changed`), and intra-pack stale-file pruning.

### Layer 1 Verification Commands & Audit Checklist (Stage 4: `reviewer`)
- Run:
  - `uv --directory server run --no-sync python -m unittest datapacks/<slug>/test_sync.py -v`
  - `uv --directory server run --no-sync python datapacks/<slug>/sync.py --dry-run`
  - `uv run --no-sync ruff check server/datapacks/<slug>` and `uv run --no-sync pyright server/datapacks/<slug>`
- Audit:
  1. **Mode Selection & Pure Data:** Confirm Mode A (`static`) is used by default; flag unnecessary Mode B (`compiled`) JSON builders unless explicitly requested or generating many repetitive JSON files from one template. Zero executable `.py` configs.
  2. **Pydantic v2 Strictness & MC 1.20.1 Grammar:** `ConfigDict(extra="forbid", strict=True)`, `pack_format == 15`, lowercase `ResourceLocation` and `data/` paths, accurate `required_mods` (no `"minecraft"`) and `reload_scope`, self-explanatory `ValueError` rationales.
  3. **Security, Pruning & Layer Boundary:** Zero symlinks/archives/secrets, atomic `os.replace()` writes, safe intra-pack pruning without touching sibling datapacks, and zero Layer 2 files (`AGENTS.md`, `.agents/`, `SKILL.md`), `deploy/prod/`, or `.env` touched.
  4. **Tests, Lint & Type Checks:** All unit tests, `--dry-run`, `ruff`, and `pyright` pass cleanly.

---

## 3. Layer 2 — AI Harness (`AGENTS.md` + `.agents/skills/<slug>-datapack/SKILL.md`)

### Deliverables (Stage 5: `implementer`)
- **Strict Boundary:** Author **only** `server/datapacks/<slug>/AGENTS.md` and `server/datapacks/<slug>/.agents/skills/<slug>-datapack/SKILL.md`. Never modify Layer 1 files (`manifest.toml`, `pack/`, `config.toml`, `schema.py`, `sync.py`, `test_sync.py`), never place `.py`/`.sh` scripts inside `.agents/`, and never register root `.agents/skills.json`.
1. **`server/datapacks/<slug>/AGENTS.md` (at datapack root, never inside `.agents/`):**
   - Concisely defines configuration scope (`manifest.toml`, `pack/` or `config.toml`), `mode`, every required Pydantic invariant, truthful `reload_scope` behavior (`reload` vs `restart` vs `restart_new_chunks`), and excluded files/secrets (including prohibition on editing `deploy/*/data/world/datapacks/` directly).
2. **`server/datapacks/<slug>/.agents/skills/<slug>-datapack/SKILL.md`:**
   - Starts with valid YAML frontmatter (`name: <slug>-datapack` and a clear `description`).
   - Skill names allow only lowercase letters, numbers, and hyphens: replace every `_` in `<slug>` with `-` in the skill folder name and `name:` (e.g. slug `tf_larger_biomes` → `tf-larger-biomes-datapack`).
   - Provides clear, accurate domain guidance: file overview, parameter/JSON reference, Minecraft 1.20.1 worldgen/gameplay impact notes, tuning trade-offs, truthful `reload_scope` behavior, and mandatory invariants.
3. **Pure Datapack Domain Hygiene (No Sync or Meta-Architecture Leak):**
   - Never mention `sync.py`, `sync_datapacks`, syncing `data/` with the repo, "Datapack Bridge", "AI Harness", or "two-layer architecture".
   - Always use repo-relative paths (`server/datapacks/<slug>/...`), relative Markdown links (never absolute host paths like `file:///home/...`), and environment-agnostic reload/restart guidance.

### Layer 2 Audit Checklist (Stage 6: `reviewer`)
1. **Placement & Hygiene:** `AGENTS.md` at `server/datapacks/<slug>/AGENTS.md`; valid `SKILL.md` frontmatter (`name: <slug>-datapack`); zero scripts inside `.agents/`; zero Layer 1 files modified.
2. **Pure Domain Content:** Zero mentions of `sync.py`, manual syncing, or meta-architecture terms; exact `server/datapacks/<slug>/...` paths; environment-agnostic reload/restart guidance.
3. **Accuracy Against Layer 1:** Every key, type, bound, `mode`, `required_mods`, `reload_scope`, and excluded file/secret rule matches `manifest.toml`, `schema.py`, and `pack/`/`config.toml`.
