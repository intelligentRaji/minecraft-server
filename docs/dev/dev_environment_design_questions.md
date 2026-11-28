# Dev Environment Design Questions & Decisions

> **Context:** Planning a second (`dev`) server environment alongside `prod` on a 32 GB Windows + WSL2 host (16 GB / 15 GiB allocated to WSL).
> **Status:** Open discussion (before implementation)

---

## 1. Established Decisions & Constraints

* **Memory & Performance Sizing (Dev):**
  * **Allocated RAM (`MEMORY`):** `3G` (comfortable for up to 2 test players and fits alongside `prod` at `6G` inside WSL's 15 GiB RAM limit).
  * **View Distance:** `5`
  * **Simulation Distance:** `2`
  * **Chunky Pre-generation:** Disabled on `dev`.
* **Runtime Isolation:**
  * `dev` must use an isolated data directory (`server/data-dev/` or equivalent) so dev worlds, player state, and generated default configs never touch `prod` (`server/data/`).
* **Current Pipeline Context (Why `dev` Is Needed):**
  * Today, `mc`'s entrypoint runs `python3 /sync_mods.py && python3 /sync_mod_configurations.py && exec /start`.
  * Adding a server mod requires booting Forge once to validate compatibility and generate default config files before `minecraft-mod-harness-manager` can onboard `server/mods/<slug>/`.
  * Running that cycle on `prod` currently triggers `modsync-api` `POST /api/reload` before Forge has even finished boot validation or config onboarding.

---

## 2. Open Design Questions

### Q1. Ports, Networking & WireGuard Access
* Should `dev` use port `25566` for Minecraft and `8081` for `modsync-api-dev`?
* Will the second tester on `dev` connect over the existing **WireGuard tunnel** (requiring `modsync-api-dev` to bind `${MODSYNC_WG_IP}:8081:8080` and share the existing `wireguard` container), or is `dev` localhost/LAN-only (`127.0.0.1:8081`)?
* If WireGuard is used for `dev`, how should VPS Caddy (if used remotely) or direct `wg0` IP routing expose port `8081`?

### Q2. `prod` from GitHub `main` vs. `dev` from Local Environment
* **Goal:** `prod` runs strictly from the GitHub `main` branch (`origin/main`), while `dev` runs from the local working tree (`develop` / feature branches).
* **Sub-questions to decide:**
  1. **Workspace separation (`git worktree` / second clone vs. single repo):** Using a separate `git worktree` (or clone) checked out on `main` for `prod` prevents local edits/branch switches in `dev` from affecting `prod`'s mounted `server/mods/`, `docker-compose.yml`, and `modsync_api/`. Does a `main` worktree/directory + manual or scripted `git pull` / `make prod-update` fit your workflow?
  2. **Handling gitignored `.jar` files (`*.jar` is in `.gitignore`):** Since GitHub `main` does not contain `.jar` binaries today, how should `prod` obtain its mod `.jar`s?
     * **Option A (Declarative Lockfile in Git):** Commit a mod manifest/lockfile (e.g., `modpack/lock.json` with Modrinth URLs/versions + SHA-256 hashes) so merging a PR to `main` defines the exact `prod` modpack and a sync script downloads/verifies missing `.jar`s.
     * **Option B (Google Drive as `prod` `.jar` source):** `prod` syncs `.jar`s from Google Drive (`minecraft-server/mods/`) while GitHub `main` supplies `server/mods/` configs and code.
     * **Option C (Separate local `modpack/` vs `modpack-dev/` folders):** Keep `modpack/` for `prod` and `modpack-dev/` for `dev`, promoting `.jar`s manually when merging to `main`.
  3. **Runtime data, worlds & secrets (`server/data/`, `.env`, `wireguard/`):** All three are gitignored and never live on GitHub.
     * **`server/data/` (worlds, player state, DBs, secrets):** Must remain persistent per environment—e.g., `prod` keeps its own live `server/data/` inside the `main` worktree (or a dedicated persistent host path), while `dev` uses an isolated `server/data-dev/` (optionally seeded from a stripped/snapshot world or fresh world).
     * **Secrets & WireGuard:** Should `prod` and `dev` use separate env files (e.g., `.env` for `prod` and `.env.dev` for `dev` with distinct `MODSYNC_CLIENT_TOKEN`, `MODSYNC_ADMIN_TOKEN`, `RCON_PASSWORD`) while sharing the single host `wireguard/` tunnel?

### Q3. Mod & Config Promotion Flow (`dev` → `prod`)
* When a new mod is tested and onboarded on `dev`, how should `server/mods/<slug>/` be promoted?
  * Workflow: test/generate configs on `dev` (`develop` / local) → onboard `server/mods/<slug>/` → open PR to `main` (runs `Lint` + `CI Tests`) → merge to `main` → update `prod` from `main`.
* Should `dev` support temporary/uncommitted config experimentation without polluting `prod`?

### Q4. Agent Permissions (`dev` vs. `prod`)
* Currently, [`minecraft-server-operations.md`](file:///home/wakaria/dev/minecraft-server/.agents/plugins/minecraft-manager/rules/minecraft-server-operations.md) requires explicit user confirmation before restarting or stopping `mc-forge-server`.
* Should agents be allowed to **restart `dev` (`mc-forge-dev`) automatically** during mod installation, boot validation, and config onboarding—while keeping strict user confirmation (and online player `list` + `save-all` checks) mandatory for **`prod`**?

### Q5. `modsync-client` & Invite Links for `dev`
* Should `Makefile` provide a separate `dev-invite-link` (pointing to `http://localhost:8081` or `http://<wg-ip>:8081` with a `dev` client token) so you and the second tester can switch/test `modsync-client` against `dev` without affecting `prod`?
