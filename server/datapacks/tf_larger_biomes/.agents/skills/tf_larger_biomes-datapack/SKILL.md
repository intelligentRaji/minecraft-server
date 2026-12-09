---
name: tf_larger_biomes-datapack
description: Inspect and configure Twilight Forest biome scaling in server/datapacks/tf_larger_biomes/pack/data/twilightforest/twilight/biome_layer_stack/random_forest_biomes.json.
---

# Twilight Forest Larger Biomes Guide (`tf_larger_biomes-datapack`)

Use this skill to inspect and tune **Twilight Forest Larger Biomes** (`server/datapacks/tf_larger_biomes/`), a static Minecraft 1.20.1 datapack targeting **The Twilight Forest** (`twilightforest-1.20.1-4.3.2508-universal.jar`).

> **Startup-Only & New-Chunks Only (`restart_new_chunks`):** Overriding `twilight/biome_layer_stack/random_forest_biomes.json` is not live-reloadable via `/reload`. Restart the server for changes to take effect; changes apply only to newly generated Twilight Forest chunks (or after resetting the dimension).

---

## 1. Configuration File Overview (`server/datapacks/tf_larger_biomes/`)

| File | Scope & Purpose | Format |
| :--- | :--- | :--- |
| `manifest.toml` | Datapack metadata: `slug`, `description`, `pack_format = 15`, `mode = "static"`, `required_mods = ["twilightforest"]`, `reload_scope = "restart_new_chunks"`. | TOML |
| `pack/pack.mcmeta` | Minecraft 1.20.1 pack descriptor (`pack_format: 15`). | JSON |
| `pack/data/twilightforest/twilight/biome_layer_stack/random_forest_biomes.json` | Twilight Forest biome layer stack with outer `twilightforest:zoom` layers controlling biome scale. | JSON |

---

## 2. Tuning Biome Scale (`random_forest_biomes.json`)

Upstream Twilight Forest uses **6 `twilightforest:zoom` layers** (`salt` `1000`, `1001`, then `stabilize` + `border`, then `1002`..`1005`). To change biome size, wrap or unwrap outer `twilightforest:zoom` objects at the top level of `random_forest_biomes.json`:

| Total `twilightforest:zoom` Layers | Extra Zooms | Scale vs. Vanilla | Notes |
| :--- | :--- | :--- | :--- |
| `6` | `0` | `1×` width / `1×` area | Vanilla Twilight Forest (outer salt `1005`). |
| `7` | `+1` | `2×` width / `4×` area | Outer salt `1006`, `fuzzy: false`. Progression landmarks stay ~230–1,850 blocks from `(0, 0)`. |
| `8` *(current)* | `+2` | `4×` width / `16×` area | Outer salt `1007`, `fuzzy: false`. Very large biomes; progression landmarks spread farther apart. |
| `9` *(max bound)* | `+3` | `8×` width / `64×` area | Maximum safe bound; verify landmark distances on `local` before deploying to bounded worlds (e.g., `prod`'s 40,000 × 40,000 border). |

Keep `"fuzzy": false` on outer zoom layers to match upstream Twilight Forest's crisp biome borders and clean stream carving (`biomes_along_streams.json`).

---

## 3. How It Interacts with Twilight Forest Worldgen

- Wrapping `twilightforest:zoom` layers at the **outermost** level scales normal forest biomes, `key_biomes` (`glacier`, `fire_swamp`, `dark_forest_center`, `final_plateau`), `companion_biomes`, and the `thornlands` ring uniformly.
- Because `biomes_along_streams.json` wraps `random_forest_biomes` with `seam` + `smooth`, Twilight streams continue to carve normal-width rivers along the enlarged biome boundaries.
- After editing on `local`, verify progression landmark reachability via RCON (`execute in twilightforest:twilight_forest positioned 0 64 0 run locate structure <id>`).

---

## 4. Mandatory Invariants

1. **Strict Schema & Bounds:** Keep `pack_format = 15`, all 5 core layer types (`random_biomes`, `key_biomes`, `companion_biomes`, `stabilize`, `border`), strictly lowercase `namespace:path` biome IDs, and total `twilightforest:zoom` count within `6..9`.
2. **World-Load Discipline:** Always restart the server after changes; expect visible biome border seams if modifying an already-explored Twilight Forest dimension without resetting it.
3. **Excluded Runtime State:** Never place runtime directories (`world/`, `logs/`, `mods/`, `config/`, `datapacks/`), symlinks, secrets, or archive/binary artifacts (`*.zip`, `*.jar`, `*.db`, `*.log`, `*.tmp`, `*.lock`) inside `server/datapacks/tf_larger_biomes/`.
