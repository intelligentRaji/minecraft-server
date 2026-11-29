# Plan: Unified Environment Builder, `modsync-api` Mod Delivery & `modpack.lock.json`

## Goal

Keep the Git repository strictly focused on **source code, templates, Dockerfiles, and `modpack.lock.json`** (zero live `data/`, `.env`, `*.jar`, or WireGuard keys in Git), deploy `dev` and `prod` through **one shared Builder** (`local` working tree for `dev`, `origin/main` via `git archive` for `prod`), and make **`modsync-api` the single mod store** for both desktop clients and `mc-server`.

---

## Target Architecture

### 1. Source Repository (Git — pure source, templates, & lockfile)
```text
minecraft-server/
├── server/
│   ├── Dockerfile                 # Thin wrapper over itzg/minecraft-server:latest
│   ├── sync_mods/                 # Package reconciling /data/mods/ via modsync-api admin endpoints
│   ├── sync_mod_configurations/   # Package running mod configs for mods delivered in data/mods/
│   ├── mods/                      # 28 mod_configs harnesses + _bridge/ + tests
│   └── modpack.lock.json          # Single lockfile (git-tracked, zero .jar binaries)
├── modsync_api/
│   ├── Dockerfile
│   └── app/                       # Client manifest/mods + admin server-manifest/mods
├── client/                        # Desktop ModSync client source
├── deploy/                        # Compose/Makefile/.env.example templates (+ wireguard)
├── builder/ (evolving ci/sync_prod/)
└── .github/workflows/             # CI/lint/release + deploy-prod.yml
```

### 2. Service Responsibilities & Runtime Mounts

#### `modsync-api` (Single Mod Holder)
- Holds or mounts the modpack source (`modpack/` folder or cache reconciled from `modpack.lock.json`; private local image builds may optionally bake it in).
- **Client API (`X-Client-Token`):**
  - `GET /api/manifest` and `GET /api/mods/{server-client,client-only}/{filename}` expose **only** client-facing mods (`server-only` stays invisible to players).
- **Server Admin API (`X-Admin-Token`, protected by `require_admin_auth`):**
  - `GET /api/admin/server-manifest` returns `server-client` + `server-only` filenames, sizes, and `sha256` hashes.
  - `GET /api/admin/mods/{server-client,server-only}/{filename}` streams the `.jar` over the internal Docker network.

#### `mc-server` (`server/Dockerfile`, `FROM itzg/minecraft-server:latest`)
- Bakes `sync_mods/`, `sync_mod_configurations.py`, and filtered `server/mods/` into `/opt/mc-sync/` (zero `.jar`s in image layers).
- **Runtime mount:** **ONLY `- ./data:/data`** (no `/modpack` mount needed; on `dev`, optional `- ../../server/mods:/opt/mc-sync/mod_configs:ro` allows live config iteration without image rebuilds).
- **Startup sequence (`depends_on: modsync-api: condition: service_healthy`):**
  1. `sync_mods` authenticates with `X-Admin-Token` to `GET http://modsync-api:8080/api/admin/server-manifest`.
  2. Reconciles `/data/mods/`: skips `.jar`s whose local `sha256` already matches, downloads only missing/updated `.jar`s into `/data/mods/` (verifying `sha256` and preserving `uid=1000` ownership), and prunes stale `.jar`s.
  3. Runs `sync_mod_configurations.py` (`mod_configs/` $\rightarrow$ `/data/`, preserving runtime state and secrets).
  4. Calls `POST /api/reload` and hands off to `/start`.

### 3. Host Environment Folders (`MC_DEV_DIR` / `MC_PROD_DIR` / `MC_WG_DIR`)
```text
<env-root>/
├── .env                 # Host-managed secrets, ports, memory
├── .deployed-commit     # Prod only: commit SHA from origin/main
├── data/                # Minecraft world, Forge runtime, /data/mods/, /data/config/
├── modpack/             # Mounted only on modsync-api (if not baked in private image)
└── runtime/             # Builder-generated Compose + build contexts
    ├── docker-compose.yml
    ├── Makefile
    ├── mc-server/
    └── modsync_api/
```

---

## Phased Implementation

### Phase 1 — `modsync-api` Admin Mod Delivery & Pull-Based `sync_mods`
1. Add `GET /api/admin/server-manifest` and `GET /api/admin/mods/{category}/{filename}` in `modsync_api/app/` (requiring `require_admin_auth`, strictly scoped to `server-client` + `server-only`).
2. Update [server/sync_mods/](../../server/sync_mods/__init__.py) to reconcile `MC_DATA_DIR/mods` (`/data/mods/` by default) strictly from `modsync-api` with atomic writes, SHA-256 verification, `uid=1000` ownership inheritance, and zero repo/dev fallback heuristics.
3. Update dev/prod Compose configs to remove the `/modpack` mount from `mc`.

### Phase 2 — `mc-server` Image (`server/Dockerfile`) & Unified Builder
1. Add `server/Dockerfile` wrapping `itzg/minecraft-server:latest` with `/opt/mc-sync/` scripts & filtered `mod_configs/`.
2. Generalize `ci/sync_prod/` into a shared builder supporting `--source local` (`dev`), `--source git:origin/main` (`prod`), and WireGuard setup, targeting external `MC_DEV_DIR` / `MC_PROD_DIR` / `MC_WG_DIR` directories cleanly outside the source repo.

### Phase 3 — Single `modpack.lock.json` Integration (Issue `#23`)
1. Track `server/modpack.lock.json` in Git (`category`, `filename`, `sha256`, `size`, `source`: `modrinth` | `gdrive`, `url` / `file_id`) with a dev lockfile generator (`POST /v2/version_files` + custom Drive upload).
2. Reconcile `modsync-api`'s modpack store from `modpack.lock.json` (`local` working lockfile on `dev`, `origin/main` lockfile on `prod`), and wire `ci/prod_deploy.py` + `.github/workflows/deploy-prod.yml` so `server-*` lock changes recreate `modsync-api` + `mc`, while `client-only` changes only update/reload `modsync-api`.

---

## Verification Checklist per Phase

- `uv run --no-sync ruff check .`, `uv run --no-sync pyright`, `uv --directory modsync_api run pytest`, and `python3 -m unittest` suites pass cleanly.
- Security tests verify `X-Client-Token` receives HTTP `401`/`403` on `/api/admin/*` and `404` on `/api/mods/server-only/*`.
- `mc-server` unit tests verify `/data/mods/` skips unchanged jars, verifies SHA-256 on download, prunes stale jars, and fails closed if `modsync-api` is unreachable or returns corrupt bytes.
- Live smoke test: both `mc-forge-dev` and `mc-forge-server` boot cleanly with only `- ./data:/data` mounted and report `(healthy)`.
