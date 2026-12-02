---
name: minecraft-gdrive-sync
description: >-
  Synchronize, upload, and prune Minecraft server mods and backups
  on Google Drive under minecraft-server/mods/.
---

# Minecraft Google Drive Synchronization Runbook

Procedures for keeping Google Drive in sync with the production modpack (`--env prod`, default: `$MC_PROD_DIR/modpack` or `deploy/prod/modpack/`) or local modpack (`--env local`: `$MC_LOCAL_DIR/modpack` or `deploy/local/modpack/`).

---

### Step 1: Synchronize Modpack with Google Drive
To upload all missing mods and automatically prune any stale/deleted mods from Drive:

```bash
# Preview changes without modifying Drive (defaults to --env prod):
python3 .agents/plugins/minecraft-manager/skills/minecraft-gdrive-sync/scripts/sync_mods_drive.py --env prod --dry-run

# Execute full two-way synchronization from production modpack:
python3 .agents/plugins/minecraft-manager/skills/minecraft-gdrive-sync/scripts/sync_mods_drive.py --env prod

# Optional: synchronize from local modpack (deploy/local/modpack/):
python3 .agents/plugins/minecraft-manager/skills/minecraft-gdrive-sync/scripts/sync_mods_drive.py --env local
```

*(Note: `sync_mods_drive.py` checks filenames only. When replacing a mod patched in-place with the same filename, run Step 3 to trash the old remote jar before running `sync_mods_drive.py`.)*

---

### Step 2: Prune Stale Files from Google Drive
If you only want to clean up remote mods that were removed locally:

```bash
# Preview what would be trashed:
python3 .agents/plugins/minecraft-manager/skills/minecraft-gdrive-sync/scripts/trash_drive.py --env prod --prune --dry-run

# Prune stale mods across all categories:
python3 .agents/plugins/minecraft-manager/skills/minecraft-gdrive-sync/scripts/trash_drive.py --env prod --prune
```

---

### Step 3: Trash Specific Mod(s) by Filename
To trash specific jar files on Google Drive:

```bash
python3 .agents/plugins/minecraft-manager/skills/minecraft-gdrive-sync/scripts/trash_drive.py --env prod <jar_filename> [<jar_filename_2> ...]
```

---

### Invariants & In-Game Safety
* **Zero Drift:** Always run `sync_mods_drive.py --env prod` after promoting mod additions, removals, or upgrades to production.
* **Non-Destructive Trashing:** Files are moved to Google Drive Trash (recoverable) rather than permanently purged.
