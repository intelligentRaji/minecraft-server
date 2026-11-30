---
name: minecraft-mod-manager
description: >-
  Step-by-step instructions for installing, synchronizing, and verifying
  Minecraft Forge 1.20.1 mods across Docker server and Windows Modrinth App client.
---

# Minecraft Mod Installation Runbook

Step-by-step procedure for installing and configuring mods in the `dev` workspace and promoting verified changes to `prod`.

---

### Step 1: Discover & Inspect Mod Compatibility
Query the mod on Modrinth for Forge 1.20.1 compatibility and inspect any required dependencies *(requires network access — use `BypassSandbox: true`)*:
```bash
python3 .agents/plugins/minecraft-manager/skills/minecraft-mod-manager/scripts/query_modrinth.py <slug>
```
*(For raw API specifications, see [references/modrinth_api.md](file:///home/wakaria/dev/minecraft-server/.agents/plugins/minecraft-manager/skills/minecraft-mod-manager/references/modrinth_api.md)).*

---

### Step 2: Download Mod into Target Category
Download or place the `.jar` file directly into the appropriate folder inside `deploy/dev/modpack/`:
* Content mods (blocks, mobs, worldgen) $\rightarrow$ `deploy/dev/modpack/server-client/`
* Headless server utilities (backups, optimization) $\rightarrow$ `deploy/dev/modpack/server-only/`
* UI / HUD / Rendering $\rightarrow$ `deploy/dev/modpack/client-only/`

```bash
python3 .agents/plugins/minecraft-manager/skills/minecraft-mod-manager/scripts/query_modrinth.py <slug> --download-to deploy/dev/modpack/<category>
```
Repeat for any required dependencies reported in Step 1.

---

### Step 3: Apply Changes & Verify on `dev` (`mc-forge-dev`)
* **For `server-client` or `server-only` mod changes:** You may autonomously run `make dev-sync-dry` to preview and `make dev-restart` to restart `mc-forge-dev` (syncing `deploy/dev/data/mods/` and dev `modsync-api`). Verify logs report ready:

```bash
make dev-logs
```
Confirm the server reports:
```text
[Server thread/INFO] [minecraft/DedicatedServer]: Done (...s)! For help, type "help"
```
If the newly installed mods generated new configuration files in `deploy/dev/data/config/` or `deploy/dev/data/world/serverconfig/`, activate **`minecraft-mod-harness-manager`** in Step 4 to create their `server/mods/<slug>/` vertical slices.
* **For `client-only` mod changes (no `mc` restart needed):** Run `make dev-reload` so dev `modsync-api` refreshes `/api/manifest`.

---

### Step 4: Create or Remove Mod Config Harness
After adding or removing a server mod (`server-client` or `server-only`) in `deploy/dev/modpack/`:

1. **After Installing a Server Mod:**
   Activate **`minecraft-mod-harness-manager`** to onboard `server/mods/<slug>/`.
2. **After Removing a Server Mod:**
   Activate **`minecraft-mod-harness-manager`** (`remove_mod_harness.py <slug>`) to delete `server/mods/<slug>/`.

---

### Step 5: Patching an Existing Mod In-Place (Same Filename)
When patching or rebuilding an existing `.jar` without changing its filename (so `deploy/dev/modpack/<category>/<mod>.jar` keeps the same name):

1. **Back up & Update `deploy/dev/modpack/`:** Keep a backup copy outside `deploy/dev/modpack/` (e.g., scratch/backups), write the patched `.jar` to `deploy/dev/modpack/<category>/<mod>.jar` (never edit only `deploy/dev/data/mods/`, which is overwritten on startup), and verify bytecode/unit tests.
2. **Apply on `dev` & Refresh `modsync-api`:**
   * **For `server-client` or `server-only`:** Ensure dev `modsync-api` is running (`make dev-up`) and run `make dev-restart` (so `mc-forge-dev` pulls the updated server mods from dev `modsync-api` into `deploy/dev/data/mods/` and notifies connected clients), then verify `make dev-logs` reports `Done (...s)!`. Because `modsync-api` tracks mods by SHA-256, `modsync-client` players automatically download the patched jar on next sync/reconnect.
   * **For `client-only`:** Run `make dev-reload` so dev `modsync-api` updates the SHA-256 in `/api/manifest`.

---

### Step 6: Promote to Production & Synchronize Google Drive (Final Step)
Never edit `deploy/prod/` directly. After changes are verified on `dev` and merged to `main` (for code/config changes):
1. **Promote to `prod` (User Confirmation Required for Server Restarts):**
   * **For `server-client` or `server-only` changes:** Obtain explicit user confirmation, check `list` and run `save-all` via `minecraft-rcon --env prod` if players may be online, promote mods with `make prod-promote-mods`, and apply runtime/restart via `make prod-update`. Verify `make prod-logs` reports `Done (...s)!`.
   * **For `client-only` changes:** With user approval, run `make prod-update-client` (`python3 -m ci sync-prod --promote-mods --categories client-only --reload`).
2. **Synchronize with Google Drive (`--env prod`):**
   * **Adding / Updating Mods:** Ask the user:
     > *"Would you like me to upload the updated production mods to your Google Drive (`minecraft-server/mods/`) for safe backup and sharing?"*
   * **Replacing a Patched Mod (Same Filename):** When activating **`minecraft-gdrive-sync`**, pass `--env prod` and ensure the old remote copy is trashed first (`trash_drive.py --env prod <jar>`) before running `sync_mods_drive.py --env prod`.
   * **Removing Mods:** Ask the user:
     > *"Would you like me to remove the deleted mods from your Google Drive (`minecraft-server/mods/`) to maintain zero drift?"*

Upon user approval, activate the **`minecraft-gdrive-sync`** skill (`--env prod`) to perform the Google Drive synchronization.

---

### Step 7: Troubleshooting Startup Errors
1. **Missing Dependency Range:** Check logs (`make dev-logs` on `dev`, `make prod-logs` on `prod`) for `Missing or unsupported mandatory dependencies: Mod ID: '<id>'`. Query and download the missing library using Steps 1–3.
2. **Headless Crash:** If a `NoClassDefFoundError` or rendering error appears, ensure no client-side UI mods were placed into `server-client/` or `server-only/`. Move them to `client-only/`, then run `make dev-restart` on `dev` (or user-confirmed `make prod-update` on `prod`) to prune them from `data/mods/`.
