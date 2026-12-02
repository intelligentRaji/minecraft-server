# Plan: Environment Builder, `modsync-api` Mod Delivery & `modpack.lock.json`

## Goal

Keep the Git repository strictly focused on **source code, Dockerfiles, and `modpack.lock.json`** (zero live `data/`, `.env`, `*.jar`, or WireGuard keys in Git), run `local` and `prod` as **standalone environments that only consume images**, and make **`modsync-api` the single mod store** for both desktop clients and `mc-server`.

## Status

| Phase | Status | Notes |
| :--- | :--- | :--- |
| 1 — `modsync-api` admin mod delivery & pull-based `sync_mods` | ✅ Done | |
| 2 — `mc-server` image & builder | ✅ Done, simplified | The builder only builds images (`python3 -m builder build`) and manages the lockfile. It does not generate environment folders. Environments are hand-maintained standalone directories. |
| 3 — `modpack.lock.json` | ✅ Done, partially | Lockfile tracked at the repo root. `source`/`url` fields and the generator's Modrinth/Drive lookup are **not** implemented: jars come from the gitignored `assets/mods/`. |
| Lockfile in the `modsync-api` image | ✅ Done | `modpack.lock.json` is baked into the image; modsync-api checks `modpack/` against it (`strict` in prod, `warn` in local). |
| Automated prod deploy | ❌ Dropped | The self-hosted-runner deploy job was removed (unsafe on a public repo). CI only publishes images; rollouts are a manual `make update` in `deploy/prod`. |

---

## Architecture

### 1. Source Repository (Git)
```text
minecraft-server/
├── server/
│   ├── Dockerfile                 # mc-server: thin wrapper over itzg/minecraft-server:latest
│   ├── sync_mods/                 # Reconciles /data/mods/ from modsync-api admin endpoints
│   ├── sync_mod_configurations/   # Applies mod configs for mods present in data/mods/
│   └── mods/                      # Per-mod config bridges (+ _bridge/ shared helpers)
├── modsync_api/                   # modsync-api image: client + admin API, admin CLI (python -m app.admin)
├── client/  client-e2e/           # Desktop ModSync client and its E2E tests
├── builder/                       # build (images from source) + modpack (lockfile check/generate/sync)
├── ci/  .github/workflows/        # GitHub Actions helpers and workflows only
├── modpack.lock.json              # Declared modpack (category, filename, size, sha256)
├── assets/mods/<category>/        # Jar cache matching the lockfile (gitignored)
└── deploy/                        # Environments (gitignored; each is its own git repo)
```

### 2. Service Responsibilities & Runtime Mounts

#### `modsync-api` (Single Mod Holder)
- Serves the environment's `modpack/` folder, mounted read-only.
- **Client API (`Authorization: Bearer <client token>`):**
  - `GET /api/manifest` and `GET /api/mods/{server-client,client-only}/{filename}` expose **only** client-facing mods (`server-only` stays invisible to players).
- **Server Admin API (`X-Admin-Token`, `require_admin_auth`):**
  - `GET /api/admin/server-manifest` returns `server-client` + `server-only` filenames, sizes, and `sha256` hashes.
  - `GET /api/admin/mods/{server-client,server-only}/{filename}` streams a jar over the internal Docker network.
  - `POST /api/reload` re-reads `modpack/` and pushes a WebSocket update when `server-client` changed.
- **Admin CLI (in the image):** `python -m app.admin reload | invite-link`, used by the environments' `make reload` / `make invite-link`.
- **Lockfile check:** the image carries `/app/modpack.lock.json` (staged into the build context by `python3 -m builder build` and the publish workflow). On startup, on reload, and on `/health` while blocked, `modpack/` is compared with it. `MODSYNC_LOCKFILE_CHECK=strict` (image default, prod) answers 503 on `/health`, manifests, and downloads until they match. `warn` (local, which mounts the checkout's lockfile) only logs.

#### `mc-server` (`server/Dockerfile`, `FROM itzg/minecraft-server:latest`)
- Bakes `sync_mods/`, `sync_mod_configurations/`, and filtered `server/mods/` into `/opt/mc-sync/` (zero `.jar`s and no tests in image layers).
- **Runtime mount:** `./data:/data`. `deploy/local` additionally mounts the repo's `server/mods` at `/opt/mc-sync/mod_configs:ro` for live config iteration without rebuilding the image.
- **Startup sequence (`depends_on: modsync-api: condition: service_healthy`):**
  1. `sync_mods` authenticates with `X-Admin-Token` to `GET http://modsync-api:8080/api/admin/server-manifest`.
  2. Reconciles `/data/mods/`: skips jars whose `sha256` already matches, downloads missing/updated jars (verifying `sha256`, preserving `uid=1000` ownership), prunes stale jars, then calls `POST /api/reload`.
  3. Runs `sync_mod_configurations` (`mod_configs/` → `/data/`, preserving runtime state and secrets).
  4. Hands off to `/start`.

### 3. Environments (`deploy/<env>/`)
```text
deploy/<env>/              # own git repo; .env, data/, modpack/ are gitignored there
├── .env  .env.example     # Settings & secrets; `make check-env` compares the two
├── docker-compose.yml     # image: ${MC_IMAGE_REGISTRY}/<image>:${MC_IMAGE_TAG}
├── Makefile               # Same commands in local and prod
├── scripts/               # Host-side checks: check-env.sh, wg-check.sh (+ lib.sh)
├── data/                  # Minecraft world, Forge runtime, data/mods/, data/config/
└── modpack/               # server-client/, server-only/, client-only/ (mounted into modsync-api)
```

| Environment | `MC_IMAGE_TAG` | Image source | Containers |
| :--- | :--- | :--- | :--- |
| `local` | `dev` | `make build` (`pull_policy: never`) | `mc-forge-local`, `mc-modsync-api-local` |
| `prod` | `prod` | GHCR, published by `publish-images.yml` | `mc-forge-server`, `mc-modsync-api` |
| `wireguard` | — | `linuxserver/wireguard` | `mc-wireguard-tunnel` |

---

## Modpack Flow

1. **Change (local):** Edit `deploy/local/modpack/<category>/`, then `make lock` in `deploy/local`. This stages the jars into `assets/mods/` and regenerates `modpack.lock.json` (`python3 -m builder modpack generate`).
2. **Review:** Commit `modpack.lock.json`. CI validates it (`python3 -m builder modpack check`).
3. **Publish:** merging to `main` rebuilds `modsync-api:prod` with the new lockfile baked in.
4. **Roll out (prod):** `make pull` in `deploy/prod`. Then `make prod-modpack` at the repo root, which runs `python3 -m builder modpack sync --from-image <prod modsync-api image>` and reconciles prod's modpack from the image's lockfile + `assets/mods/`. Then `make update` in `deploy/prod`. The strict check keeps Minecraft from starting if this step is skipped.

## Open Items

- **Lockfile sources:** Add `source` (`modrinth` | `gdrive`) and `url` / `file_id` per mod so an environment can fetch jars without a local `assets/mods/` copy.

---

## Verification Checklist

- `make lint` (Ruff + Pyright) and `make test` (server, bridge, per-mod, CI, builder, `modsync_api`, client) pass.
- Security tests verify the client token receives HTTP `401`/`403` on `/api/admin/*` and `404` on `/api/mods/server-only/*`.
- `mc-server` unit tests verify `/data/mods/` skips unchanged jars, verifies SHA-256 on download, prunes stale jars, and fails closed if `modsync-api` is unreachable or returns corrupt bytes.
- `modsync_api` lockfile tests cover strict (503 + recovery), warn, off, and invalid lockfiles. `builder` tests cover lockfile staging and `--from-image`.
- Live smoke test: `mc-forge-local` (`deploy/local`, `make up`) and `mc-forge-server` (`deploy/prod`, `make update`) boot cleanly and report `(healthy)`.
