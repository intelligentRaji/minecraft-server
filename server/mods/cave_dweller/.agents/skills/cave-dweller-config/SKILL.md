---
name: cave-dweller-config
description: Tune Better Cave Dweller (disguised in-game as "Cave Ambience") - how often the creature spawns and makes noises, where it can appear, and how dangerous it is.
---

# Better Cave Dweller Configuration

In-game this mod is disguised as "Cave Ambience", so that players don't know it is installed.

File: `server/mods/cave_dweller/configs/serverconfig/cave_dweller-server.toml`

## Rarity (tuned for this server)
Goal: about one spawn per 5 hours underground, so that others doubt the witness.

| Key | Server value | Mod default | Meaning |
| :--- | :--- | :--- | :--- |
| `spawn_chance_per_tick` | 0.0000028 | 0.005 | Chance per tick once the timer is done: about 5 hours underground per spawn |
| `can_spawn_min` / `can_spawn_max` | 60 / 60 | 300 / 600 | Short fixed timer, in seconds |
| `can_spawn_cooldown_chance` | 0.0 | 0.4 | A cooldown *replaces* the normal timer; disabled |
| `reset_noise_min` / `reset_noise_max` | 86400 / 86400 | 240 / 360 | Effectively no ambient noises |
| `only_play_noise_to_target` | true | false | Only the targeted player hears it |
| `maximum_amount` | 1 | 3 | Dwellers that can exist at once |

These values are enforced by `server/mods/cave_dweller/schema.py`. To change one, update both files.

To change the rarity, adjust `spawn_chance_per_tick`: average hours underground per spawn is `1 / (chance * 72000)`. The spawn timer resets on server restart, the per-tick chance is unaffected.

The timer only runs while someone is at or below `spawn_height` in low sky light, and is shared by all players in the dimension.

## Lethality (tuned for this server)
| Key | Server value | Mod default |
| :--- | :--- | :--- |
| `maximum_health` | 10000.0 | 60.0 |
| `attack_damage` | 1000.0 | 6.0 |
| `can_disable_shields` | true | false |

Health above 1024 relies on the AttributeFix mod raising the vanilla cap.

## Other useful keys
- `spawn_height` (40): depth at which it can start to spawn.
- `allow_surface_spawn` (false), `dimension_whitelist` (overworld only).
- `can_break_door` (true), `can_climb` (true): turn off to make bases safer.
- `movement_speed` (0.5).
- `time_until_leave` (300) / `time_until_leave_chase` (30): seconds before it gives up.

## Testing
To see it quickly, use `/summon` with tab-completion to find the `cave_dweller` entity and spawn it on a test server.
