---
name: minecraft-rcon
description: >-
  Execute live Minecraft server commands against mc-forge-local (local) or
  mc-forge-server (prod) via RCON (rcon-cli), including batched commands, player
  administration (give, tp, gamemode, whitelist), server inspection, and LuckPerms
  administration.
---

# Minecraft RCON Runbook

Shared procedure and helper script for running live server commands on the Docker Forge 1.20.1 servers (`mc-forge-local` for `local`, `mc-forge-server` for `prod`) via `rcon-cli`.

> **Environment Required:** If the user has not explicitly named `local` or `prod`, activate **`minecraft-env-manager`** and ask the user which environment to target before running `rcon.py`.

---

## Quick Usage

Ensure the target server is running (`make local-status` for `local`, `cd deploy/prod && make status` for `prod`), then use [rcon.py](file:///home/wakaria/dev/minecraft-server/.agents/plugins/minecraft-manager/skills/minecraft-rcon/scripts/rcon.py) with an explicit `--env` (`local` or `prod`):

```bash
# Preview without executing:
python3 .agents/plugins/minecraft-manager/skills/minecraft-rcon/scripts/rcon.py --env local --dry-run "list"

# Run a single command on local (mc-forge-local):
python3 .agents/plugins/minecraft-manager/skills/minecraft-rcon/scripts/rcon.py --env local "list"

# Run on prod (mc-forge-server):
python3 .agents/plugins/minecraft-manager/skills/minecraft-rcon/scripts/rcon.py --env prod "give Wakaria minecraft:diamond 25"

# Batch multiple commands in a single invocation:
python3 .agents/plugins/minecraft-manager/skills/minecraft-rcon/scripts/rcon.py --env prod "save-all" "say Server saved!"
```

---

## Common Server Commands

| Task | Command |
| :--- | :--- |
| Check online players | `list` |
| Give items to a player | `give <player> <item_id> [count]` |
| Teleport / gamemode | `tp <target> <dest>`, `gamemode <mode> <player>` |
| Broadcast message | `say <message>` |
| Force world save | `save-all` |
| Set time / weather | `time set day`, `weather clear` |
| Whitelist management | `whitelist add <player>`, `whitelist remove <player>`, `whitelist list` |
| LuckPerms group permission | `lp group <group> permission set <node> true` |
| LuckPerms user group | `lp user <uuid_or_name> parent set <group>` |

---

## Operational Notes & Gotchas

- **Environment Flag (`--env local|prod`, Required):** `rcon.py` requires `--env local` (`mc-forge-local`) or `--env prod` (`mc-forge-server`) explicitly on every invocation.
- **LuckPerms stdout on Forge 1.20.1:** `lp` commands execute asynchronously and return empty stdout over `rcon-cli`. To verify LuckPerms state, run `lp export <name>` and inspect `$MC_LOCAL_DIR/data/config/luckperms/<name>.json.gz` (`local`, defaulting to `deploy/local/data/`) or `$MC_PROD_DIR/data/config/luckperms/<name>.json.gz` (`prod`, defaulting to `deploy/prod/data/`), then remove the temporary export afterward.
- **Offline-mode player UUIDs:** Because the server runs in offline mode, LuckPerms cannot look up Mojang UUIDs for players who have not joined since LuckPerms was installed. Resolve the player's UUID from `deploy/local/data/usercache.json` (`local`) or `$MC_PROD_DIR/data/usercache.json` (`prod`) via `minecraft-role-manager` when targeting offline players.
- **Connection refused on port `25575`:** If `mc-forge-local` or `mc-forge-server` just restarted, wait for `make local-status` / `cd deploy/prod && make status` to report `healthy` before retrying RCON.
- **Docker socket in sandboxed runs:** If `make local-status` or `rcon.py` fails with `dial unix /var/run/docker.sock: connect: no such file or directory`, `/var/run/docker.sock` is likely blocked by sandbox isolation rather than Docker being stopped. Try sandboxed first, then re-run outside the sandbox with user approval if blocked.
- **Safety guardrails:** On `prod`, confirm with the user before running disruptive commands (`stop`, `kick`, `ban`, `pardon`, `whitelist off`, `difficulty`, or `gamerule` changes).
