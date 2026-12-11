# Better Cave Dweller — Mod Rules (`server/mods/cave_dweller/`)

## 1. In-Game Disguise
This is **Better Cave Dweller** 2.0 (a repackaged Cave Dweller Evolved 1.7.0): a creature that spawns in caves, screams and chases players. In-game it is disguised as "Cave Ambience", and the server owner is the only one who should know what it is.
- Never use the real name in anything players can see (chat, server messages, mod names, client files).
- The installed jar is `cave-ambience-1.20.1-2.0.jar`: the original with its visible names changed (creature name `???`, spawn egg "Strange Pebble"). The mod ID is unchanged. When updating the mod, apply the same renaming again.

## 2. Configuration Scope
- Edit `server/mods/cave_dweller/configs/serverconfig/cave_dweller-server.toml`.
- For key meanings and tuning guidance, activate the [`cave-dweller-config` skill](./.agents/skills/cave-dweller-config/SKILL.md).

## 3. Server Invariants
1. The creature is meant to be **rare** (about one spawn per 5 hours underground, so players doubt it exists) but **deadly**: 10000 health and one-hit kills.
2. The spawn chance, spawn timers, noise settings, `maximum_amount`, health, damage and shield disabling are fixed to the customized values. Change them only if the user asks, and update `server/mods/cave_dweller/schema.py` to match.
3. Keep every section and key; no unknown keys. Types and ranges follow the `#Range:` comments in the file.
4. Restart the server after changes.

## 4. Excluded Files
- Never place world, log or mod state, symlinks, secrets, or binary/archive files in `server/mods/cave_dweller/configs/`.
