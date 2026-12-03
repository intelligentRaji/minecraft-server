---
name: minecraft-mod-manager
description: >-
  Step-by-step instructions for installing, synchronizing, and verifying
  Minecraft Forge 1.20.1 mods across Docker server and Windows Modrinth App client.
---

# Minecraft Mod Installation Runbook

Step-by-step procedure for installing and configuring mods in the `local` workspace, updating `modpack.lock.json` / `assets/mods/`, and rolling verified releases out to `prod`.

> **Dev-Only Modification Gate:** Adding, upgrading, patching, or removing mods cannot be done directly on `prod` (`MODSYNC_LOCKFILE_CHECK=strict` enforces `modpack.lock.json` baked into `modsync-api:prod` from `main`). If the user asks to modify mods on `prod`, explain this and ask whether they would like to do it in `local` (dev) first.

---

### Step 1: Discover & Inspect Mod Compatibility
Query the mod on Modrinth for Forge 1.20.1 compatibility and inspect any required dependencies *(requires network access — use `BypassSandbox: true`)*:
```bash
python3 .agents/plugins/minecraft-manager/skills/minecraft-mod-manager/scripts/query_modrinth.py <slug>
```
*(For raw API specifications, see [references/modrinth_api.md](file:///home/wakaria/dev/minecraft-server/.agents/plugins/minecraft-manager/skills/minecraft-mod-manager/references/modrinth_api.md)).*

---

### Step 2: Download Mod into Target Category
Download or place the `.jar` file directly into the appropriate folder inside `deploy/local/modpack/`:
* Content mods (blocks, mobs, worldgen) $\rightarrow$ `deploy/local/modpack/server-client/`
* Headless server utilities (backups, optimization) $\rightarrow$ `deploy/local/modpack/server-only/`
* UI / HUD / Rendering $\rightarrow$ `deploy/local/modpack/client-only/`

```bash
python3 .agents/plugins/minecraft-manager/skills/minecraft-mod-manager/scripts/query_modrinth.py <slug> --download-to deploy/local/modpack/<category>
```
Repeat for any required dependencies reported in Step 1.

---

### Step 3: Apply Changes, Lock & Verify on `local` (`mc-forge-local`)
* **For `server-client` or `server-only` mod changes:** Ensure the local stack is running (`make local-up`), optionally preview server mod sync with `make local-sync-mods-dry`, and run `make local-restart` to restart `mc-forge-local` (pulling server mods from local `modsync-api` into `deploy/local/data/mods/` and running `sync_mod_configurations`). Verify logs report ready:
  ```bash
  make local-logs
  ```
  Confirm the server reports:
  ```text
  [Server thread/INFO] [minecraft/DedicatedServer]: Done (...s)! For help, type "help"
  ```
  If the newly installed mods generated new configuration files in `deploy/local/data/config/` or `deploy/local/data/world/serverconfig/`, activate **`minecraft-mod-harness-manager`** in Step 4 to create their `server/mods/<slug>/` vertical slices.
* **For `client-only` mod changes (no `mc` restart needed):** Run `make local-reload` so local `modsync-api` refreshes `/api/manifest`.
* **Stage jars & regenerate `modpack.lock.json`:** After verifying locally, stage jars into `assets/mods/` and update the tracked `modpack.lock.json`:
  ```bash
  make local-lock-dry && make local-lock
  make local-reload   # confirms the "modpack differs from the lockfile" warning clears
  ```

---

### Step 4: Create or Remove Mod Config Harness
After adding or removing a server mod (`server-client` or `server-only`) in `deploy/local/modpack/`:

1. **After Installing a Server Mod:**
   Activate **`minecraft-mod-harness-manager`** to onboard `server/mods/<slug>/`.
2. **After Removing a Server Mod:**
   Activate **`minecraft-mod-harness-manager`** (`remove_mod_harness.py <slug>`) to delete `server/mods/<slug>/`.

---

### Step 5: Patching an Existing Mod In-Place (Same Filename)
When patching or rebuilding an existing `.jar` without changing its filename (so `deploy/local/modpack/<category>/<mod>.jar` keeps the same name):

1. **Back up & Update `deploy/local/modpack/`:** Keep a backup copy outside `deploy/local/modpack/` (e.g., scratch/backups), write the patched `.jar` to `deploy/local/modpack/<category>/<mod>.jar` (never edit only `deploy/local/data/mods/`, which is overwritten on startup), and verify bytecode/unit tests.
2. **Apply on `local` & Refresh Lockfile:**
   * **For `server-client` or `server-only`:** Ensure local `modsync-api` is running (`make local-up`) and run `make local-restart` (so `mc-forge-local` pulls the updated server mods from local `modsync-api` into `deploy/local/data/mods/` and notifies connected clients), then verify `make local-logs` reports `Done (...s)!`.
   * **For `client-only`:** Run `make local-reload` so local `modsync-api` updates the SHA-256 in `/api/manifest`.
   * Run `make local-lock && make local-reload` so `assets/mods/` and `modpack.lock.json` record the updated SHA-256.

---

### Step 6: Release to Production & Synchronize Google Drive (Final Step)
Never hand-edit `deploy/prod/modpack/` or `deploy/prod/data/`. After `modpack.lock.json` (and any `server/mods/<slug>/` changes) are verified on `local` and merged to `main` (so CI `publish-images.yml` rebuilds and pushes `:prod` images to GHCR):

1. **Roll Out to `prod` (User Confirmation Required):**
   * Obtain explicit user confirmation before touching `deploy/prod/`.
   * Pull the new `:prod` images without restarting anything: `cd deploy/prod && make pull`.
   * Reconcile `deploy/prod/modpack/` from the lockfile baked into the pulled `modsync-api:prod` image (using `assets/mods/`):
     ```bash
     make prod-modpack DRY=1 && make prod-modpack
     ```
   * **Apply on `mc-forge-server`:** If players may be online, check `list` via `minecraft-rcon --env prod`, then run `cd deploy/prod && make update` (saves the world, stops `mc`, and recreates the stack) and verify `cd deploy/prod && make logs` reports `Done (...s)!` *(or `cd deploy/prod && make reload` if only `client-only` mods changed and no image changed)*.
2. **Synchronize with Google Drive (`--env prod`):**
   * **Adding / Updating Mods:** Ask the user:
     > *"Would you like me to upload the updated production mods to your Google Drive (`minecraft-server/mods/`) for safe backup and sharing?"*
   * **Replacing a Patched Mod (Same Filename):** When activating **`minecraft-gdrive-sync`**, pass `--env prod` and ensure the old remote copy is trashed first (`trash_drive.py --env prod <jar>`) before running `sync_mods_drive.py --env prod`.
   * **Removing Mods:** Ask the user:
     > *"Would you like me to remove the deleted mods from your Google Drive (`minecraft-server/mods/`) to maintain zero drift?"*

Upon user approval, activate the **`minecraft-gdrive-sync`** skill (`--env prod`) to perform the Google Drive synchronization.

---

### Step 7: Troubleshooting Startup Errors
1. **Missing Dependency Range:** Check logs (`make local-logs` on `local`, `cd deploy/prod && make logs` on `prod`) for `Missing or unsupported mandatory dependencies: Mod ID: '<id>'`. Query and download the missing library using Steps 1–3.
2. **Headless Crash:** If a `NoClassDefFoundError` or rendering error appears, ensure no client-side UI mods were placed into `server-client/` or `server-only/`. Move them to `client-only/`, then run `make local-restart` on `local` (or `make local-lock`, merge to `main`, and run user-confirmed `make prod-modpack` + `cd deploy/prod && make update` on `prod`) to prune them from `data/mods/`.
