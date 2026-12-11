# Cave Ambience — Mod Rules (`server/mods/cave_ambience/`)

## 1. What This Really Is
"Cave Ambience" is a disguise for **Better Cave Dweller** 2.0 (a repackaged Cave Dweller Evolved 1.7.0): a creature that spawns in caves, screams and chases players. The server owner is the only one who should know.
- Never use the real name in anything players can see (chat, server messages, mod names, client files). It belongs only in this file and the config skill, apart from the technical mod ID.
- The installed jar is `cave-ambience-1.20.1-2.0.jar`: the original with its visible names changed (creature name `???`, spawn egg "Strange Pebble"). When updating the mod, apply the same renaming again.
- The Forge mod ID is still `cave_dweller`, declared in `server/mods/cave_ambience/slice.toml`. The server reads the config as `cave_dweller-server.toml`, so do not change either.

## 2. Configuration Scope
- Edit `server/mods/cave_ambience/configs/serverconfig/cave_ambience-server.toml`.
- For key meanings and tuning guidance, activate the [`cave_ambience-config` skill](./.agents/skills/cave_ambience-config/SKILL.md).

## 3. Server Invariants
1. The creature is meant to be **extremely rare** (about one sighting per week, so players doubt it exists).
2. The spawn chance, spawn timers, noise settings and `maximum_amount` are fixed to the customized values. Change them only if the user asks, and update `server/mods/cave_ambience/schema.py` to match.
3. Keep every section and key; no unknown keys. Types and ranges follow the `#Range:` comments in the file.
4. Restart the server after changes.

## 4. Excluded Files
- Never place world, log or mod state, symlinks, secrets, or binary/archive files in `server/mods/cave_ambience/configs/`.
