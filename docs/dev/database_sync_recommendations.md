# Database & Live Runtime State Synchronization Recommendations (`dev` ↔ `prod`)

> **Companion To:** [dev_environment_design_questions.md](./dev_environment_design_questions.md)  
> **Scope:** Handling embedded databases (`.mv.db`, `.db`, `.sqlite`) and non-modpack runtime state across isolated `dev` (`server/data/`) and `prod` (`server/prod/data/`) environments.

---

## 1. Current Mod Runtime Storage Inventory

Verified against `server/data/` and `server/mods/`:

| Mod / Subsystem | Storage Type | Location(s) | Cross-Env Policy |
| :--- | :--- | :--- | :--- |
| **LuckPerms** | Embedded H2 RDB | `config/luckperms/luckperms-h2-v2.mv.db` | Isolated per env; sync `dev` → `prod` via commands/migrations (never copy `.mv.db` to `prod`). |
| **Paradigm Essentials** | Embedded SQLite RDB | `config/paradigm/data/paradigm.db`, `config/paradigm/storage.json` | Strictly per-env live player/server runtime state (`internalPermissionsEnable: false`). |
| **Distant Horizons** | Embedded SQLite RDB | `world/{data,DIM-1/data,DIM1/data}/DistantHorizons.sqlite*` | Strictly world-specific LOD cache; never synced between envs. |
| **CoreCommands** | Flat JSON runtime state | `config/corecommands/{homes,warps,spawn,afkstatus,deathlocation,lastlocation,logoutposition,playerjoinstatus,rules,tparequests}.json` | Strictly per-env runtime state; replay admin changes via RCON. |
| **FCM Clans** | World NBT + LuckPerms suffix | `world/data/fcmclans_state.dat` + `lp user <uuid> meta setsuffix 100 "<tag>"` | Live `prod` player/clan state; never overwritten by `dev`. |
| **Create / SimpleBackups / Collective / JEI** | World NBT / text / archives | `create_logistics.dat`, `simplebackups.dat`, `itemnametranslation.txt`, `mezz_config/server-id.txt` | Strictly per-env runtime state. |
| **Secrets & Credentials** | JSON / env files | `config/paradigm/discord.json`, `.env`, `server/prod/.env` | Strictly per-env; never synced or committed to Git. |

---

## 2. Core Guardrails

1. **Never overwrite `prod` `.mv.db`, `.db`, `.sqlite*`, or `.dat` files from `dev`:** Doing so destroys live players' ranks, FCM Clans suffixes, `/home`s, `/warp`s, and world state.
2. **Do not share a single external SQL database (e.g., MySQL/PostgreSQL) between `dev` and `prod`:** Keeping isolated H2/SQLite databases ensures experimental permission changes or mistakes in `dev` cannot affect `prod`.
3. **Never commit databases or runtime artifacts to Git:** Enforced by [`.gitignore`](file:///home/wakaria/dev/minecraft-server/.gitignore) (`*.db`, `*.mv.db`, `*.sqlite*`, `/server/data/`, `/server/prod/`) and per-mod `sync.py` guards.
4. **Keep `prod` backups inclusive of `config/luckperms/`:** Include `server/prod/data/config/luckperms/luckperms-h2-v2.mv.db` alongside `world/` and `config/` in manual snapshots.
5. **Safe reverse sync (`prod` → `dev`):** Copying `server/prod/data/config/luckperms/luckperms-h2-v2.mv.db` (or exporting/importing via LuckPerms) into a stopped `dev` `server/data/` is safe when mirroring `prod` ranks/groups into `dev`.

---

## 3. Ways to Release DB Changes Tested in `dev` as a `prod` Patch

When a server release tested in `dev` requires database state changes in `prod` without wiping live player data:

### Recommendation 1: Versioned Command Migrations (`lp` / RCON Scripts) *(Recommended Default)*
* **Best for:** LuckPerms permissions/groups and in-game admin state (warps, gamerules, whitelist).
* **How it works:**
  * Record the exact commands tested in `dev` into a numbered migration file in Git (e.g., `server/migrations/001_add_mod_perms.txt` with `lp group default permission set ...`).
  * Track applied migration IDs locally in a gitignored marker file (e.g., `server/prod/data/.applied_migrations.json`) and execute only new migrations via `rcon.py --env prod`.
* **Why:** Zero downtime, preserves all live `prod` players and FCM Clans suffixes, and keeps changes reviewable in PRs.

### Recommendation 2: LuckPerms Split Storage (`split-storage`)
* **Best for:** Frequent, declarative editing of LuckPerms groups and tracks in Git.
* **How it works:**
  * In [`luckperms.conf`](file:///home/wakaria/dev/minecraft-server/server/mods/luckperms/configs/luckperms.conf#L185-L196), enable `split-storage.enabled = true` with `group = "yaml"` (or `"json"`) and `track = "yaml"`, while keeping `user = "h2"`, `uuid = "h2"`, and `log = "h2"`.
  * Groups and tracks become plain-text YAML/JSON files managed under `server/mods/luckperms/configs/` and synced from `main` → `prod`, while live player ranks and clan suffixes stay untouched in `luckperms-h2-v2.mv.db`.
* **Prerequisite:** Requires updating [`server/mods/luckperms/AGENTS.md`](file:///home/wakaria/dev/minecraft-server/server/mods/luckperms/AGENTS.md) and `server/mods/luckperms/sync.py` (which currently enforce `storage-method = "h2"` and exclude `yaml-storage/` / `json-storage/`), plus a one-time migration of existing groups out of H2.

### Recommendation 3: Idempotent SQL / JSON Patch Scripts
* **Best for:** Patches needing row/schema updates in `paradigm.db` (SQLite), future SQL-backed mods, or key-level additions to runtime JSONs (`corecommands/warps.json`).
* **How it works:**
  * Run a numbered Python migration script while `prod`'s `mc` container is **stopped** (e.g., inside `make prod-update`):
    1. Take an automatic pre-patch `.bak` backup of the target `.db` / `.json`.
    2. Apply idempotent `INSERT OR IGNORE` / `UPSERT` / `ALTER TABLE` statements (or JSON key merges) without overwriting player-owned rows.
    3. Record the applied migration ID locally so it never re-runs.

### Recommendation 4: Pre-Release Staging Test on a Clone of `prod` Data
* **Best for:** Verifying complex DB patches before touching live `prod`.
* **How it works:**
  1. Copy `server/prod/data/config/luckperms/luckperms-h2-v2.mv.db` (and `paradigm.db` if relevant) into stopped `dev` (`server/data/`).
  2. Run the migration script/commands against `dev` and boot `mc-forge-dev`.
  3. Confirm existing player ranks, clan suffixes, homes, and new patch changes all work together before merging to `main` and applying to `prod`.
