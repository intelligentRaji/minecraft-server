# Minecraft Forge 1.20.1 Server & ModSync Monorepo

This monorepo contains the source for a modded Forge 1.20.1 Minecraft server and **ModSync**, which keeps players' mods in sync with the server:

- **`server/`** — The `mc-server` image (wraps [`itzg/minecraft-server`](https://github.com/itzg/docker-minecraft-server)): the startup mod sync (`sync_mods/`), mod-config sync (`sync_mod_configurations/`), and per-mod configuration bridges (`server/mods/<slug>/`).
- **`modsync_api/`** — The `modsync-api` image: FastAPI WebSocket + HTTP service that serves the modpack to players and to the server, plus an admin CLI (`python -m app.admin`).
- **`client/`** — `modsync-client`, the background synchronizer & tray app players install (`client-e2e/` holds its end-to-end tests).
- **`modpack.lock.json`** — The declared modpack: every mod jar with its category, size, and SHA-256. The jars themselves live in the gitignored `assets/mods/<category>/`.
- **`builder/`** — Developer tooling: `python3 -m builder build` (images from source) and `python3 -m builder modpack` (lockfile check / generate / sync).
- **`ci/`** & **`.github/workflows/`** — GitHub Actions helpers and workflows.

Running environments live under the gitignored `deploy/` and are **not** part of this repository (see [Environments](#environments)).

## Server Specifications
- **Edition:** Java Edition
- **Version:** 1.20.1
- **Mod Loader:** Forge
- **Allocated RAM:** 6 GB (`MC_MEMORY` in the prod environment's `.env`)
- **Ports:** `25565` (Minecraft), `80`/`443` (Caddy HTTPS/WSS reverse proxy for ModSync)

---

## How It Fits Together

1. **Images** — CI builds `ghcr.io/intelligentraji/mc-server` and `ghcr.io/intelligentraji/modsync-api`. Locally, `make build` produces the same image names from source.
2. **Modpack** — An environment's `modpack/` folder (`server-client/`, `server-only/`, `client-only/`) is reconciled from `modpack.lock.json` + `assets/mods/`. `modsync-api` serves it read-only and checks it against the lockfile baked into its image (see [Lockfile Check](#lockfile-check)).
3. **Server startup** — `mc-server` waits for `modsync-api` to be healthy, downloads its `server-client` + `server-only` mods into `data/mods/` (skipping unchanged jars, verifying SHA-256, pruning stale ones), applies mod configs from `server/mods/`, then starts Forge.
4. **Players** — `modsync-client` downloads the `server-client` + `client-only` mods and receives live updates over WebSocket.

---

## Environments

Each environment is a standalone directory under `deploy/` with its own git repository (secrets, world data, and keys are ignored there). Environments never reference this repository's files; they only use images.

| Environment | Images | Purpose |
| :--- | :--- | :--- |
| `deploy/local` | `:dev`, built locally by `make build` (never pulled) | Development stack (Minecraft on `25566`, `modsync-api` on `8081`) |
| `deploy/prod` | `:prod`, pulled from GHCR | Production stack |
| `deploy/wireguard` | `linuxserver/wireguard` | WireGuard tunnel (`mc-wireguard-tunnel`) to the VPS |

Run commands from inside an environment (`cd deploy/<env> && make <command>`). Local and prod share the same commands:

| Command | Description |
| :--- | :--- |
| `make check-env` | Verify `.env` defines every key from `.env.example` |
| `make wg-check` | Verify the tunnel is healthy and its interface carries `MODSYNC_WG_IP` |
| `make up` | Preflight, then start the stack (prod pulls images; local builds them first) |
| `make down` | Stop and remove the stack's containers |
| `make restart` | Ensure `modsync-api` is up and restart Minecraft (re-syncs server mods & configs) |
| `make update` | *(prod)* Save the world, pull images, and recreate the stack |
| `make reload` | Make `modsync-api` re-read `modpack/` without restarting (for `client-only` changes) |
| `make status` / `make logs` / `make modsync-logs` | Container status / follow Minecraft logs / follow `modsync-api` logs |
| `make sync-mods-dry` | Preview the server's mod sync (runs inside the `mc` container) |
| `make invite-link` | Print the `modsync://` invite link for players |
| `make chunky-*` | Chunky pre-generation: `progress`, `start`, `pause`, `continue`, `cancel`, `selection` |

Both `local` and `prod` refuse to run `up`, `restart`, and (`prod`) `update` unless `make check-env` and `make wg-check` pass.

---

## Development

### Repository Commands (repo root)
| Command | Description |
| :--- | :--- |
| `make build` | Build both images from source (`IMAGES="mc-server modsync-api"`, `TAG=dev`); modsync-api bakes in `modpack.lock.json` |
| `make lint` | Ruff + Pyright across the repository |
| `make test` | Server, mod bridge, per-mod, CI, builder, `modsync_api`, and client unit tests |
| `make client-build` | Build the standalone client binary via PyInstaller |
| `make client-e2e` | Run client end-to-end tests against the built binary |
| `make prod-modpack` | Sync `deploy/prod/modpack` from the lockfile in prod's pulled `modsync-api` image (`DRY=1` previews) |
| `make local-<target>` | Shortcut for `make -C deploy/local <target>` |
| `make prod-<target>` | Shortcut for `make -C deploy/prod <target>` |
| `make wg-<target>` | Shortcut for `make -C deploy/wireguard <target>` |

### Local Server Loop
```bash
cd deploy/local
make up              # builds :dev images from source, then starts the stack
make logs            # wait for: [Server thread/INFO]: Done (...s)!
make down
```

---

## Managing Mods

Mods are declared in `modpack.lock.json` and grouped by category:

| Category | Delivered to | Examples |
| :--- | :--- | :--- |
| `server-client` | Server **and** players | Content mods (blocks, mobs, worldgen) |
| `server-only` | Server only | Admin, performance, backups |
| `client-only` | Players only | Rendering, HUD, UI |

### Changing the Modpack (local)
```bash
cd deploy/local
# add/remove jars in modpack/<category>/, then:
make restart                   # server-client / server-only changes
make reload                    # client-only changes (no restart)
make lock-dry && make lock     # stage jars into assets/mods/ and regenerate modpack.lock.json
make reload                    # re-check: the "modpack differs from the lockfile" warning clears
```
Commit the updated `modpack.lock.json`. The jars stay in the gitignored `assets/mods/`.

### Releasing to Production
Prod always runs `main`'s lockfile: it is baked into the `modsync-api:prod` image, and a lockfile change on `main` rebuilds that image.

1. Merge to `main`. **Publish Docker Images** rebuilds only the images whose source (or, for `modsync-api`, `modpack.lock.json`) changed and pushes `:prod` (+ `:latest`, `:sha-<commit>`).
2. Pull the new images without restarting anything: `make pull` in `deploy/prod`.
3. Sync prod's modpack from the lockfile **inside the pulled image** (needs the jars in `assets/mods/`):
   ```bash
   make prod-modpack DRY=1   # preview
   make prod-modpack
   ```
4. Apply it in `deploy/prod`: `make update` (or `make reload` when only `client-only` mods changed and the image is unchanged).

If you run `make update` before syncing, prod's `modsync-api` stays unhealthy and Minecraft does not start. Run `make prod-modpack`: health recovers within seconds, then `make up`.

### Lockfile Check
`modsync-api` compares its `modpack/` with the lockfile at `MODSYNC_LOCKFILE` (default `/app/modpack.lock.json`, baked into the image) on startup and on every `make reload`:

| `MODSYNC_LOCKFILE_CHECK` | Used by | On a difference (missing, extra, or changed jars) |
| :--- | :--- | :--- |
| `strict` *(image default)* | `deploy/prod` | `/health` returns 503 and manifests/downloads return 503, so Minecraft won't start; `make reload` exits non-zero with the difference |
| `warn` | `deploy/local` | Logged and shown by `make reload`; everything is still served. Local mounts the checkout's `modpack.lock.json` over the baked-in copy |
| `off` | Tests, running from source | No check |

---

## Installed Mods

### `server-client` (Server & Client)
| Mod | Jar |
| :--- | :--- |
| AttributeFix | `AttributeFix-Forge-1.20.1-21.0.5.jar` |
| Biomes O' Plenty | `BiomesOPlenty-forge-1.20.1-19.0.0.96.jar` |
| Botania | `Botania-1.20.1-456-FORGE.jar` |
| ChickenChunks | `ChickenChunks-1.20.1-2.10.0.100-universal.jar` |
| CodeChickenLib *(ChickenChunks dep)* | `CodeChickenLib-1.20.1-4.4.0.528-universal.jar` |
| CoreCommands | `corecommands-2.0.1.jar` |
| Create | `create-1.20.1-6.0.8.jar` |
| Create: Slice & Dice | `sliceanddice-forge-3.6.0.jar` |
| Create: Ultimate Factory | `create_ultimate_factory-2.2.4-forge-1.20.1.jar` |
| Curios API | `curios-forge-5.14.1+1.20.1.jar` |
| Dynamic Trees - Biomes O' Plenty | `DynamicTreesBOP-1.20.1-3.3.4.jar` |
| Dynamic Trees | `DynamicTrees-1.20.1-1.4.11.jar` |
| Event Wrapper | `eventwrapper-forge-1.20.1-1.1.4.jar` |
| Every Compat (Wood Good) | `everycomp-1.20-2.9.29-forge.jar` |
| ExtraBotany | `extrabotany-forge-1.20.1-1.9.2.jar` |
| Farmer's Cutting: Biomes O' Plenty | `farmers-cutting-biomes-o-plenty-1.0.0.jar` |
| Farmer's Delight | `FarmersDelight-1.20.1-1.3.4.jar` |
| FCM Clans | `fcmclans-0.1.0.jar` |
| GlitchCore | `GlitchCore-forge-1.20.1-0.0.1.1.jar` |
| Handcrafted | `handcrafted-forge-1.20.1-3.0.6.jar` |
| ItemProductionLib | `ItemProductionLib-1.20.1-1.0.2b-all.jar` |
| Jade | `Jade-1.20.1-Forge-11.13.3.jar` |
| Just Enough Items (JEI) | `jei-1.20.1-forge-15.74.0.234.jar` |
| Just Enough Resources (JER) | `JustEnoughResources-1.20.1-1.4.0.247.jar` |
| Kotlin for Forge *(Create: Slice & Dice dep)* | `kotlinforforge-4.12.0-all.jar` |
| Moonlight Lib | `moonlight-1.20-2.16.39-forge.jar` |
| Passive Skill Tree | `PassiveSkillTree-1.20.1-BETA-0.6.14a-all.jar` |
| Patchouli *(Botania dep)* | `Patchouli-1.20.1-85-FORGE.jar` |
| Platform *(Vanilla Backport dep)* | `Platform-forge-1.20.1-1.4.2.jar` |
| Resourceful Lib | `resourcefullib-forge-1.20.1-2.1.29.jar` |
| TerraBlender | `TerraBlender-forge-1.20.1-3.0.1.11.jar` |
| Twilight Forest - Dungeons & Villages | `tf_dnv-1.2.3.jar` |
| Twilight Forest | `twilightforest-1.20.1-4.3.2508-universal.jar` |
| Vanilla Backport *(worldgen disabled in `config/vanillabackport-common.toml`; Bundles of Bravery enabled)* | `VanillaBackport-forge-1.20.1-1.2.2.jar` |

### `server-only` (Server Only)
| Mod | Jar |
| :--- | :--- |
| Chunky | `Chunky-1.3.146.jar` |
| Collective *(Double Doors dep)* | `collective-1.20.1-8.88.jar` |
| Double Doors | `doubledoors-1.20.1-7.5.jar` |
| FerriteCore | `ferritecore-6.0.1-forge.jar` |
| LuckPerms | `LuckPerms-Forge-5.4.102.jar` |
| ModernFix | `modernfix-forge-5.27.91+mc1.20.1.jar` |
| Paradigm | `Paradigm-forge-1.20.1-2.5.4.jar` |
| Simple Backups | `SimpleBackups-1.20.1-3.1.24.jar` |

### `client-only` (Client Only)
| Mod | Jar |
| :--- | :--- |
| AppleSkin | `appleskin-forge-mc1.20.1-2.5.1.jar` |
| Better Ping Display | `BetterPingDisplay-1.20.1-1.1.jar` |
| Controlling | `Controlling-forge-1.20.1-12.0.2.jar` |
| Distant Horizons | `DistantHorizons-3.3.3-1.20.1-fabric-forge.jar` |
| Embeddium | `embeddium-0.3.31+mc1.20.1.jar` |
| JourneyMap | `journeymap-forge-1.20.1-6.0.7.jar` |
| Mouse Tweaks | `MouseTweaks-forge-mc1.20.1-2.25.1.jar` |
| Oculus | `oculus-mc1.20.1-1.8.0.jar` |
| Searchables | `Searchables-forge-1.20.1-1.0.3.jar` |

---

## Connecting to the Server
- **Players:** Install the ModSync client ([user guide](docs/client-application/user-guide.md)) and open the invite link from `make invite-link` (or enter the server URL), then join the Minecraft server at the address shared by the server owner.
- **On the host:** `localhost:25565` (prod) or `localhost:25566` (local).

### VPS Reverse Proxy (Caddy over WireGuard)

Caddy runs directly on the VPS (`/opt/modsync-caddy/`) and proxies `/api/*`, `/ws`, and `/health` over the WireGuard tunnel to `10.100.0.2:8080`.
* Without a domain: Caddy listens on `:80` and players connect to `http://<VPS_IP>`.
* With a domain: replace `:80` in the VPS `Caddyfile` with `mods.yourdomain.com` so Caddy automatically provisions Let's Encrypt HTTPS/WSS on port `443`.

---

## CI/CD

| Workflow | Trigger | What it does |
| :--- | :--- | :--- |
| `ci.yml` | Pull requests to `main` / `develop` | Unit tests, `modpack.lock.json` validation, client E2E when client/API/CI files change |
| `lint.yml` | Pull requests to `main` / `develop` | Ruff + Pyright |
| `publish-images.yml` | Pushes to `develop` / `main` touching `server/`, `modsync_api/`, or `modpack.lock.json`; manual | Builds changed images: `develop` → `:dev`, `main` → `:prod` + `:latest` |
| `release-client.yml` | Pushes to `main` touching the client; `client-v*` tags; manual | Builds `ModSync.exe` (Windows) and `ModSync-linux`, and publishes a GitHub Release when the client version is new |

Rolling images out to production is always a manual `make update` in `deploy/prod`.

---

## Server Commands (`CoreCommands`)

Players and server operators have access to the following built-in commands:

### Player Commands
| Command | Description |
| :--- | :--- |
| `/home [name]` / `/sethome [name]` | Teleport to or set a named home |
| `/delhome <name>` / `/homes` | Delete a home or view clickable list of homes |
| `/warp [name]` / `/warps` | Teleport to a server warp or list all warps |
| `/spawn` | Teleport to world spawn |
| `/back` | Teleport back to your last location or death point |
| `/rtp` | Randomly teleport to a safe location in the wild |
| `/tpa <player>` / `/tpahere <player>` | Send teleport request to a player |
| `/tpaccept` / `/tpdeny` / `/tpcancel` | Accept, deny, or cancel a teleport request |
| `/msg <player>` / `/reply` | Send private whispers |
| `/ping` / `/afk` / `/playtime` | Check latency, toggle AFK, or view total playtime |

### Operator & Moderation Commands (OP Only)
| Command | Description |
| :--- | :--- |
| `/setwarp <name>` / `/delwarp <name>` | Create or remove a public server warp |
| `/setspawn` | Set world spawn to current location |
| `/tempban <player> <time> [reason]` | Temporarily ban a player (e.g. `/tempban Steve 1d`) |
| `/unban <player>` / `/checkban <player>` | Unban player or check active ban details |
| `/mute <player>` / `/unmute <player>` | Mute or unmute a player in chat |
| `/freeze <player>` | Freeze a player in place |
| `/invsee <player>` | Inspect a player's inventory, armor, and off-hand |
| `/fly` / `/god` / `/heal` / `/feed` | Toggle flight, invulnerability, or restore health/hunger |
| `/region wand` / `/region create <name>` | Define and manage protected areas and flags |
