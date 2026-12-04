# Technical Design Document: In-Game GitHub Issue Reporter (`/issue`)

> **Companion To:**
> - [minecraft_ai_guide_tdd.md](./minecraft_ai_guide_tdd.md)
> - [minecraft_ai_messaging_and_storage_tdd.md](./minecraft_ai_messaging_and_storage_tdd.md)
> - [minecraft_ai_doc_curator_tdd.md](./minecraft_ai_doc_curator_tdd.md)
>
> **Target Platform:** Minecraft Forge 1.20.1 (`server-only`) + Python 3.12 FastAPI / Google ADK Sidecar  
> **Interface:** In-Game Minecraft Native Chat (`/issue <description>`, `/issue bug <description>`, `/issue idea <description>`, `/issue help`)  
> **Status:** Draft Architecture & Implementation Plan (v1)  

---

## 1. Executive Summary & Architectural Alignment

### 1.1 Problem
When players hit bugs, broken mod interactions, lag spikes, or have server improvement ideas, reporting them requires leaving the game, opening GitHub, writing out what mod/dimension/item was involved, and checking whether someone already reported the same issue. As a result, bugs go unreported or arrive as vague, duplicate reports.

### 1.2 Solution
Build a **separate server-side Forge 1.20.1 mod (`mc-issue-reporter`)** backed by the shared **`mc-ai-sidecar`** (Python 3.12 + FastAPI + Google ADK) that:
1. Captures the player's raw `/issue` message plus lightweight live context (dimension, biome, held item, health, modpack version) in `< 1 ms` without blocking the Minecraft tick loop.
2. Uses a **local hybrid vector + keyword index (`sqlite-vec` + `FTS5` + `fastembed`)** of repository GitHub issues to retrieve only the **top 3–5 candidate duplicates** (`~400–800` tokens instead of dumping every open issue into the prompt).
3. Runs a Google ADK `IssueReporterAgent` (Gemini 2.5 Flash with strict Pydantic `output_schema`) to:
   * **Detect duplicates:** Verify live status against GitHub and tell the player the issue is already open (with its current status and clickable link).
   * **Format new issues:** Transform rough in-game chat text into a clean, well-structured GitHub issue with title, Markdown body, context table, and allowlisted labels.
   * **Filter non-issues:** Catch accidental gameplay questions (e.g. `/issue how do I fight the Lich?`) and redirect the player to `/ask` without polluting GitHub.

### 1.3 Why `mc-core` + Separate Feature Mods + Shared Sidecar?
* **Shared Library Mod (`mc-core.jar`) + Separate Feature Mods (`mc-issue-reporter.jar`, later `mc-ai-guide.jar`) in `deploy/local/modpack/server-only/`:**
  * **Idiomatic Forge reuse without ShadowJar/remapping headaches:** `mc-core` is a tiny Forge library mod (same pattern as `collective` / `moonlight` already in the modpack) that owns shared Java utilities (`SidecarHttpClient`, `ChatHelper` for Tellraw rendering, `PlayerContextExtractor`, and env config). Feature mods depend on `mc-core` via `mods.toml`—no Jar-in-Jar bundling or duplicate-package classloader collisions.
  * **Fault & lifecycle isolation:** `/issue` remains its own feature mod with independent commands, LuckPerms nodes (`issuereporter.use`), and config (`server/mods/<slug>/`), decoupled from `mc-ai-guide` (`/ask`).
  * **Faster Phase 2 entry point:** Validates the multi-module Forge 1.20.1 Gradle workspace (`projects/`), Brigadier commands, async `HttpClient`, Tellraw rendering, and `modpack/server-only/` deployment on a small, well-bounded mod first.
* **Shared `mc-ai-sidecar` Container:**
  * Keeps GitHub credentials strictly out of the Minecraft JVM container (isolated in `mc-ai-sidecar` `.env`).
  * Stands up the exact Python foundation already planned for `GuideBot` and `DocCurator`—FastAPI, `google-adk`, `fastembed` + `sqlite-vec` + `FTS5`, `cachetools.TTLCache`, and `APScheduler`—so Milestone 1 of `GuideBot` plugs straight into the same container.
  * Enables future cross-feature synergy without recompiling Java (e.g., `GuideBot` suggesting `/issue`, or `/issue` reports about wrong docs enqueueing a `DocAction` into `doc_action_queue`).

---

## 2. System Architecture & End-to-End Flow

### 2.1 Component Diagram

```mermaid
flowchart TD
    subgraph MC["Minecraft Container (mc-forge-local / mc-forge-server)"]
        Player["Player in Minecraft Client\n(/issue <description>)"]
        Cmd["Forge Brigadier Command\n(/issue, /issue bug, /issue idea, /issue help)"]
        Ctx["Player Context Extractor\n(Dimension, Biome, Held Item, Version)"]
        Http["Async HTTP Client\n(java.net.http.HttpClient + CompletableFuture)"]
        Renderer["Tellraw Chat Renderer\n(MutableComponent + ClickEvent.OpenUrl)"]

        Player -->|"Chat Command"| Cmd
        Cmd --> Ctx
        Ctx --> Http
        Http -.->|"MinecraftServer.execute()"| Renderer
        Renderer -->|"Private System Message"| Player
    end

    subgraph Sidecar["Shared AI Sidecar Container (mc-ai-sidecar: Python 3.12 + FastAPI + ADK)"]
        API["POST /api/v1/issues\n(Token Auth + TTLCache Rate Limiter)"]
        PreSearch["Deterministic Hybrid Pre-Search\n(fastembed + sqlite-vec + FTS5 -> Top 5)"]
        Agent["ADK IssueReporterAgent\n(Gemini 2.5 Flash + IssueTriageDecision)"]
        GHClient["Async GitHub REST Client\n(httpx + Fine-Grained PAT)"]
        SyncJob["APScheduler Sync Job\n(Startup + ETag Incremental Poll every 15m)"]
        SQLite["SQLite Store (sidecar.db)\n(github_issues + sqlite-vec + FTS5)"]

        API --> PreSearch
        PreSearch <--> SQLite
        PreSearch -->|"Top-5 Candidates + Player Context"| Agent
        Agent -->|"CREATE_NEW / DUPLICATE_FOUND / NOT_AN_ISSUE"| GHClient
        GHClient -->|"Write-Through Index Update"| SQLite
        SyncJob <-->|"Upsert Open & Recent Closed"| SQLite
        SyncJob <-->|"ETag Poll"| GHClient
    end

    subgraph External["External Services"]
        GitHub["GitHub REST API\n(Target Server Repository Issues)"]
        Gemini["Google Gemini 2.5 Flash\n(Structured JSON output_schema)"]
    end

    Http <-->|"Internal Docker Network (HTTP/JSON)"| API
    Agent <--> Gemini
    GHClient <--> GitHub
```

### 2.2 Request Sequence

```mermaid
sequenceDiagram
    participant P as Player (Minecraft)
    participant M as mc-issue-reporter (Forge Mod)
    participant F as FastAPI (mc-ai-sidecar)
    participant V as SQLite Hybrid Index (sqlite-vec + FTS5)
    participant A as ADK IssueReporterAgent (Gemini 2.5 Flash)
    participant GH as GitHub REST API

    P->>M: /issue waystone teleports me into void in twilight forest
    M->>M: Check LuckPerms + extract PlayerContext (< 1 ms)
    M->>F: Async POST /api/v1/issues (X-Sidecar-Token)
    F->>F: Enforce per-player cooldown & daily quota (TTLCache)
    F->>V: Hybrid search top-5 similar issues (fastembed + sqlite-vec + FTS5)
    V-->>F: Candidate issues (#14, #29, ...)
    F->>A: Run IssueReporterAgent(raw_text, player_context, top_5_candidates)
    A-->>F: IssueTriageDecision (CREATE_NEW | DUPLICATE_FOUND | NOT_AN_ISSUE)

    alt DUPLICATE_FOUND (e.g. #14)
        F->>GH: GET /repos/{owner}/{repo}/issues/14 (+ latest comments)
        GH-->>F: Live state, labels, latest status summary
        opt Optional "+1" Comment Enabled
            F->>GH: POST /repos/{owner}/{repo}/issues/14/comments
        end
        F-->>M: HTTP 200 (status="duplicate", issue_number=14, status_summary, url)
    else CREATE_NEW
        F->>GH: POST /repos/{owner}/{repo}/issues (formatted title, body, labels)
        GH-->>F: Created issue #47 + html_url
        F->>V: Write-through embed & upsert #47 into SQLite index
        F-->>M: HTTP 200 (status="created", issue_number=47, title, url)
    else NOT_AN_ISSUE
        F-->>M: HTTP 200 (status="not_an_issue", reason, hint="Try /ask ...")
    end

    M->>P: Render color-coded Tellraw message (+ clickable URL)
```

---

## 3. Detailed Component Design

### 3.1 Multi-Module Forge Workspace (`projects/mc-core/` + `projects/mc-issue-reporter/`)
* **Technology:** Java 17, Minecraft Forge MDK 1.20.1 (`47.3.0+`), multi-module Gradle workspace.
* **Deployment Targets:** Both JARs deploy to `deploy/local/modpack/server-only/` (zero client installation required):
  * `mc-core-<version>.jar` — shared server-only library mod (`modid = mccore`).
  * `mc-issue-reporter-<version>.jar` — feature mod (`modid = mcissuereporter`), declaring `mccore` as a required dependency in `mods.toml`.

```text
projects/
├── settings.gradle              # include 'mc-core', 'mc-issue-reporter' (later 'mc-ai-guide')
├── build.gradle                 # shared Java 17 + Forge 1.20.1 toolchain defaults
├── mc-core/                     # Shared library mod (mc-core.jar) with decoupled domain packages
│   └── src/main/java/com/myserver/mccore/
│       ├── player/
│       │   └── PlayerContextExtractor.java  # < 1 ms ServerPlayer snapshot (extensible for GuideBot)
│       ├── chat/
│       │   └── ChatHelper.java              # Shared MutableComponent / ChatFormatting / ClickEvent renderer + main-thread execute
│       └── sidecar/
│           ├── SidecarHttpClient.java       # Async HttpClient.sendAsync + X-Sidecar-Token + timeout
│           └── SidecarConfig.java           # Shared AI_SIDECAR_URL / AI_SIDECAR_TOKEN env reader
└── mc-issue-reporter/           # Feature mod (mc-issue-reporter.jar)
    └── src/main/java/.../
        ├── IssueReporterMod.java    # Mod entrypoint + Brigadier registration
        └── IssueCommand.java        # /issue, /issue bug, /issue idea, /issue help + LuckPerms check
```

#### Command Surface (Brigadier)
| Command | Behavior |
| :--- | :--- |
| `/issue <description...>` | Submits a general issue report (agent infers `bug` vs `enhancement`). |
| `/issue bug <description...>` | Submits with category hint `bug`. |
| `/issue idea <description...>` | Submits with category hint `enhancement`. |
| `/issue help` | Prints usage, cooldown/daily limits, and what context is attached. |

#### Permissions & Validation
* **Permission Node:** `issuereporter.use` (granted to `group.default` via LuckPerms; bypass cooldown optionally via `issuereporter.bypass_cooldown` for staff).
* **Client-Side (Mod) Pre-Checks:**
  * Minimum message length (e.g., `>= 10` characters) and maximum length (`<= 500` characters) to avoid empty or spammy payloads.
  * Immediate non-blocking acknowledgement in chat: `§7[IssueReporter] Checking existing issues and formatting your report...§r`.
* **Thread Safety:** Uses `java.net.http.HttpClient.sendAsync(...)` with a 15-second request timeout. All `CompletableFuture` callbacks marshal chat output back onto the main server thread via `server.execute(...)`.

#### Context Snapshot Extracted in Java (`< 1 ms`)
| Field | Forge Source | Privacy Note |
| :--- | :--- | :--- |
| `player_name` / `player_uuid` | `ServerPlayer` | Used for rate-limiting & attribution (UUID never published in public GitHub bodies). |
| `dimension` | `player.level().dimension().location()` | Safe to include (e.g. `twilightforest:twilight_forest`). |
| `biome` | `player.level().getBiome(player.blockPosition())` | Safe to include. |
| `coordinates` | `player.blockPosition()` | **Gated by server config** (`include_coordinates`, default `false` for public repos). |
| `held_item` | `player.getMainHandItem()` | Registry ID only (e.g. `waystones:warp_stone`), no NBT secrets. |
| `health` / `game_mode` | `ServerPlayer` | Helps diagnose combat/survival bugs. |
| `server_version` | Mod / Forge / MC version | Useful for triage across modpack updates. |

#### Mod Configuration
* Non-secret settings (sidecar URL default `http://mc-ai-sidecar:8000`, timeout ms, `include_coordinates`, min/max length) live in the mod's TOML config managed through the standard `server/mods/mc-issue-reporter/` Mod Bridge pattern.
* The shared internal auth token (`AI_SIDECAR_TOKEN`) is read from container environment variables (`System.getenv("AI_SIDECAR_TOKEN")`), never committed to git.

---

### 3.2 Shared AI Sidecar (`mc-ai-sidecar/`)

Standing up `mc-ai-sidecar/` now creates the shared backend for **both** `/issue` and the upcoming `/ask` (`GuideBot`) + `DocCurator` features:

```text
mc-ai-sidecar/
├── Dockerfile
├── pyproject.toml
├── src/mc_ai_sidecar/
│   ├── main.py                  # FastAPI app factory, lifespan, router registration
│   ├── config.py                # Pydantic Settings from env vars
│   ├── deps.py                  # Typed app.state FastAPI DI providers
│   ├── auth.py                  # Internal X-Sidecar-Token guard (expand to auth/ when needed)
│   ├── rate_limit.py            # Shared TTLCache cooldowns & daily quotas
│   ├── db.py                    # SQLite connection + sqlite-vec + FTS5 bootstrap
│   ├── embeddings.py            # Shared fastembed (paraphrase-multilingual-MiniLM-L12-v2) via asyncio.to_thread
│   ├── routes/
│   │   ├── health.py            # Public: GET /health
│   │   └── v1/                  # Protected by default via APIRouter(dependencies=[Depends(require_sidecar_token)])
│   │       ├── __init__.py
│   │       ├── auth.py          # GET /api/v1/auth/check
│   │       └── issues.py        # POST /api/v1/issues, POST /api/v1/issues/sync (Milestone 2)
│   └── issues/
│       ├── schemas.py           # IssueReportRequest, IssueTriageDecision, IssueReportResponse
│       ├── index.py             # Hybrid sqlite-vec + FTS5 issue search & upsert
│       ├── github_client.py     # Async httpx GitHub REST client (ETag sync, get, create, comment)
│       ├── sync.py              # Startup sync + APScheduler periodic ETag incremental sync
│       └── agent.py             # Google ADK LlmAgent (IssueReporterAgent)
└── tests/
```

---

### 3.3 Hybrid Vector + Keyword Issue Index (`sqlite-vec` + `FTS5`)

#### Why Pre-Retrieve Top-K Instead of Passing All Issues?
| Approach | Input Tokens per `/issue` | Latency | Scales to 500+ Issues? |
| :--- | :--- | :--- | :--- |
| Dump all open issues into prompt | ~15,000–60,000+ tokens | Slow (2–5s+) | No (hits cost & context limits) |
| **Local `sqlite-vec` + `FTS5` Top-5** | **~400–800 tokens** | **< 30 ms search** | **Yes (constant token budget)** |

#### SQLite Schema (`sidecar.db`)
```sql
CREATE TABLE IF NOT EXISTS github_issues (
    issue_number INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    body_summary TEXT NOT NULL,       -- Truncated/cleaned markdown body (max ~1,500 chars)
    state TEXT NOT NULL,              -- 'open' | 'closed'
    state_reason TEXT,                -- 'completed' | 'not_planned' | NULL
    labels_json TEXT NOT NULL,        -- JSON array of label names
    html_url TEXT NOT NULL,
    updated_at TEXT NOT NULL,         -- ISO-8601 UTC from GitHub
    content_hash TEXT NOT NULL        -- SHA-256 of (title + body_summary) to skip redundant re-embedding
);

-- Vector table via sqlite-vec (384 dims for sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2)
CREATE VIRTUAL TABLE IF NOT EXISTS github_issues_vec USING vec0(
    issue_number INTEGER PRIMARY KEY,
    embedding float[384]
);

-- Exact keyword search via FTS5 (BM25) for mod IDs, item names, commands
CREATE VIRTUAL TABLE IF NOT EXISTS github_issues_fts USING fts5(
    issue_number UNINDEXED,
    title,
    body_summary,
    labels
);

CREATE TABLE IF NOT EXISTS sync_state (
    key TEXT PRIMARY KEY,             -- e.g. 'github_issues'
    etag TEXT,
    last_synced_at TEXT
);
```

#### Retrieval Scoring
* Run `fastembed` embedding generation in `await asyncio.to_thread(...)` so the FastAPI event loop stays responsive (matching [minecraft_ai_guide_tdd.md](file:///home/wakaria/dev/minecraft-server/docs/dev/minecraft_ai_guide_tdd.md#L238)).
* Combine `sqlite-vec` cosine similarity and `FTS5` BM25 rank via **Reciprocal Rank Fusion (RRF)** to select the **top 5** unique candidate issues (prioritizing `open` issues plus issues closed within the last 30 days).

#### Three-Part Index Freshness Strategy (No Public Webhooks Needed)
1. **Startup Sync:** On container boot, fetch all `open` issues and `closed` issues updated in the last 30 days (`GET /repos/{owner}/{repo}/issues?state=all&since=...`, filtering out PRs where `pull_request` key is present). Only re-embed rows whose `content_hash` changed.
2. **Write-Through on Creation:** Whenever `POST /api/v1/issues` creates a new GitHub issue, immediately embed and upsert it into `github_issues`, `github_issues_vec`, and `github_issues_fts` so another player reporting the same bug seconds later hits the duplicate check immediately.
3. **Periodic Incremental Sync (`APScheduler`):** Every **15 minutes** (configurable via `ISSUE_SYNC_INTERVAL_MINUTES=15`), poll `GET /repos/{owner}/{repo}/issues?state=all&since=<last_synced_at>` with the saved `If-None-Match: <etag>` header. When nothing changed on GitHub, GitHub returns **`304 Not Modified`** (0 rate-limit cost).
4. **Live Status Verification on Duplicate Match:** Whenever the ADK agent identifies a duplicate `#N`, the sidecar performs a single live `GET /repos/{owner}/{repo}/issues/{N}` (and fetches the latest 1–2 comments) before replying to the player—guaranteeing the status shown in Minecraft chat is never stale.

---

## 4. API & Structured Output Contracts

### 4.1 Mod $\rightarrow$ Sidecar Request (`POST /api/v1/issues`)
```json
{
  "player_uuid": "069a79f4-44e9-4726-a5be-fca90e38aaf5",
  "player_name": "Wakaria",
  "category_hint": "bug",
  "raw_message": "waystone in twilight forest teleports me under the ground and i suffocate",
  "context": {
    "dimension": "twilightforest:twilight_forest",
    "biome": "twilightforest:firefly_forest",
    "held_item": "waystones:warp_stone",
    "health": 14.0,
    "game_mode": "survival",
    "coordinates": null,
    "server_version": "Forge 1.20.1"
  }
}
```

### 4.2 ADK Agent `output_schema` (`IssueTriageDecision`)
```python
class IssueTriageDecision(BaseModel):
    decision: Literal["CREATE_NEW", "DUPLICATE_FOUND", "NOT_AN_ISSUE"]
    # Populated when decision == "DUPLICATE_FOUND"
    duplicate_issue_number: int | None = None
    duplicate_explanation: str | None = None
    # Populated when decision == "CREATE_NEW"
    formatted_title: str | None = None
    formatted_body_markdown: str | None = None
    labels: list[Literal["bug", "enhancement", "mod-conflict", "performance", "docs", "player-report"]] = []
    # Populated when decision == "NOT_AN_ISSUE"
    player_guidance: str | None = None
```
* **Deterministic Label Guard:** Even with Pydantic `Literal[...]`, the sidecar enforces a strict allowlist and always appends `"player-report"` so automated issues are easy to filter on GitHub.

### 4.3 Sidecar $\rightarrow$ Mod Response (`IssueReportResponse`)
```json
{
  "outcome": "duplicate",
  "issue_number": 14,
  "title": "Waystone teleport in Twilight Forest places player underground",
  "issue_state": "open",
  "status_summary": "Open (in-progress) — Admin noted a fix is scheduled for the next modpack update.",
  "url": "https://github.com/owner/repo/issues/14",
  "message": "This issue is already reported (#14) and currently in progress.",
  "retry_after_seconds": null
}
```
(`outcome` is one of `"created"`, `"duplicate"`, `"not_an_issue"`, or `"rate_limited"`. The sidecar returns pure structured data only; `mc-core`'s `chat/` package owns all Minecraft `MutableComponent` colors, prefixes, and clickable `ClickEvent.OpenUrl` rendering.)

### 4.4 In-Game Tellraw Formatting
* **Created:**
  `§6[IssueReporter]§r §aIssue #47 created:§r Waystone teleport in Twilight Forest causes suffocation §b§n[Open on GitHub]§r` *(clickable `ClickEvent.OpenUrl`)*
* **Duplicate Found:**
  `§6[IssueReporter]§r §eAlready reported as #14§r (Waystone teleport in Twilight Forest places player underground)`
  `§7 • Status:§r Open (in-progress) — Fix scheduled for next modpack update. §b§n[View #14]§r`
* **Not an Issue:**
  `§6[IssueReporter]§r §bThat looks like a gameplay question rather than a bug report. Try §e/ask§b instead!§r`
* **Sidecar Unreachable Fallback:**
  `§c[IssueReporter] Issue reporting service is temporarily unavailable. Please try again later.§r`

### 4.5 Standardized GitHub Issue & Duplicate Comment Format

To keep every player-submitted issue consistent and prevent the LLM from hallucinating or omitting telemetry, **the LLM only authors the human-readable summary/details**, while **deterministic Python code** renders the final Markdown body using a fixed standard template:

#### Standard New Issue Body (`CREATE_NEW`)
```markdown
## Summary
<ADK-formatted concise description of the issue or idea>

## Details & Context
<ADK-formatted structured bullets extracted from the player's report>

> **Original In-Game Report (`<player_name>`):**
> <sanitized raw_message>

## Server & Player Data
| Field | Value |
| :--- | :--- |
| **Reporter** | `<player_name>` |
| **Category** | `<bug / enhancement>` |
| **Dimension** | `<dimension>` |
| **Biome** | `<biome>` |
| **Held Item** | `<held_item>` |
| **Health / Mode** | `<health> HP` / `<game_mode>` |
| **Server Version** | `<server_version>` |
| **Reported At (UTC)** | `<iso_timestamp>` |
```
*(Exact coordinates are omitted by default unless `ISSUE_INCLUDE_COORDS=true`.)*

#### Standard Duplicate Occurrence Comment (`DUPLICATE_FOUND`, configurable via `ISSUE_COMMENT_ON_DUPLICATE=true`)
When another player hits an already-open issue, the sidecar appends a compact standardized data block as a comment so admins can see frequency and additional environments without creating duplicate issues:

```markdown
### Additional Occurrence (`<player_name>`)
> <sanitized raw_message>

| Dimension | Biome | Held Item | Server Version | Reported At (UTC) |
| :--- | :--- | :--- | :--- | :--- |
| `<dimension>` | `<biome>` | `<held_item>` | `<server_version>` | `<iso_timestamp>` |
```

---

## 5. Security, Privacy & Abuse Guardrails

1. **Least-Privilege GitHub Credentials:**
   * Use a **GitHub Fine-Grained PAT** (or GitHub App installation token) scoped strictly to **one repository** with **`Issues: Read and Write`** only.
   * Store `GITHUB_TOKEN`, `GITHUB_REPO`, `GEMINI_API_KEY`, and `AI_SIDECAR_TOKEN` exclusively in `deploy/local/.env` and `deploy/prod/.env` (passed only to `mc-ai-sidecar`, never to `mc` except `AI_SIDECAR_TOKEN`).
2. **Rate Limiting & Anti-Spam (`TTLCache`):**
   * Per-player cooldown: **60 seconds** between `/issue` requests.
   * Per-player daily cap: **5 created issues / 24 hours** (duplicate hits do not need to consume the creation quota, though they still respect the 60s cooldown).
   * Global circuit breaker: max **20 created issues / hour** server-wide to protect against coordinated spam.
3. **Prompt-Injection Hardening:**
   * Wrap `raw_message` in explicit untrusted-input delimiters inside the ADK instruction (`<player_report>...</player_report>`).
   * The ADK agent has **no write tools**—it only emits structured JSON (`IssueTriageDecision`). Deterministic Python code validates lengths, sanitizes Markdown mentions (`@everyone`, `@username` pings stripped/escaped so players cannot spam GitHub notifications), enforces the label allowlist, and performs the GitHub REST call.
4. **Public vs. Private Repo Privacy:**
   * Default `ISSUE_INCLUDE_COORDS=false` so players' base coordinates are never accidentally leaked onto a public GitHub issue.
   * Never include `player_uuid`, IP addresses, server secrets, or full inventory dumps in GitHub issue bodies.

---

## 6. Repository, Docker & CI Integration

1. **Docker Image Build (`builder/images.py`):**
   * Add a third spec to `IMAGE_SPECS` in [builder/images.py](file:///home/wakaria/dev/minecraft-server/builder/images.py#L13-L21):
     ```python
     {"image": "mc-ai-sidecar", "context": "mc-ai-sidecar", "dockerfile": "mc-ai-sidecar/Dockerfile", "stage": ""}
     ```
   * Enables `make build` and CI publishing (`ghcr.io/intelligentraji/mc-ai-sidecar:dev|prod`) with zero bespoke build scripts.
2. **Docker Compose (`deploy/local/docker-compose.yml` & `deploy/prod/docker-compose.yml`):**
   * Add `mc-ai-sidecar` service on the default Compose network (no public host ports exposed; internal port `8000` only) with a persistent volume for `/app/data` (`sidecar.db`) and `/health` healthcheck.
   * Pass `AI_SIDECAR_URL=http://mc-ai-sidecar:8000` and `AI_SIDECAR_TOKEN=${AI_SIDECAR_TOKEN}` to `mc`.
   * Keep `mc` startup **independent** of `mc-ai-sidecar` health (no hard `depends_on: condition: service_healthy`) so Minecraft always boots even if the sidecar is offline.
3. **Modpack & Lockfile Workflow (`local` first):**
   * Build `mc-core-<version>.jar` and `mc-issue-reporter-<version>.jar` via `./gradlew build` in `projects/`, place both in `deploy/local/modpack/server-only/`, run `make local-lock` and `make local-reload`, and verify clean server boot via `make local-logs`.
4. **Lint & Test Integration (`Makefile`):**
   * Register `mc-ai-sidecar` in `ruff.toml` / `pyrightconfig.json` and add `uv --directory mc-ai-sidecar run pytest -v` to `make test`.

---

## 7. Implementation Roadmap & Milestones

```mermaid
flowchart LR
    M1["Milestone 1:\nmc-ai-sidecar Skeleton & Hybrid Issue Index"] --> M2["Milestone 2:\nADK IssueReporterAgent & GitHub Client"]
    M2 --> M3["Milestone 3:\nForge 1.20.1 Mod (mc-issue-reporter)"]
    M3 --> M4["Milestone 4:\nDocker Compose & Local E2E Verification"]
    M4 --> M5["Milestone 5:\nHardening, Prod Rollout & GuideBot Reuse"]
```

### Milestone 1: `mc-ai-sidecar` Skeleton & Hybrid Issue Index
* Scaffold `mc-ai-sidecar/` with `pyproject.toml`, `Dockerfile`, FastAPI `/health`, token auth, `TTLCache` rate limiter, and `builder/images.py` registration.
* Build `db.py` (`sqlite-vec` + `FTS5`), `embeddings.py` (`fastembed` offloaded via `asyncio.to_thread`), and `issues/index.py` (hybrid RRF search + upsert).
* Unit tests (`pytest`) verifying semantic + keyword duplicate matching on synthetic Minecraft issue fixtures.

### Milestone 2: GitHub Client, Sync Scheduler & ADK `IssueReporterAgent`
* Implement `issues/github_client.py` (`httpx.AsyncClient` with `ETag` polling, live issue/comment fetch, issue creation, optional "+1" comment, `@mention` sanitization).
* Implement `issues/sync.py` (startup sync + `APScheduler` 15m incremental poll).
* Implement `issues/agent.py` (Google ADK `LlmAgent` with Gemini 2.5 Flash + `IssueTriageDecision` `output_schema`) and `POST /api/v1/issues`.
* Unit tests with mocked GitHub transport (`httpx.MockTransport`) and stubbed ADK responses covering `CREATE_NEW`, `DUPLICATE_FOUND`, `NOT_AN_ISSUE`, rate limiting, and GitHub failure fallbacks.

### Milestone 3: Multi-Module Forge 1.20.1 Workspace (`projects/mc-core/` + `projects/mc-issue-reporter/`)
* Initialize multi-module Gradle root under `projects/` targeting Java 17 + Forge 1.20.1 (`server-only`).
* Build `mc-core` (`SidecarHttpClient`, `ChatHelper` with `MutableComponent` / `ChatFormatting` / `ClickEvent.OpenUrl` + `server.execute`, `PlayerContextExtractor`, `SidecarConfig`).
* Build `mc-issue-reporter` depending on `mc-core` (Brigadier `/issue` command tree + LuckPerms `issuereporter.use` check).
* Add per-mod config harness under `server/mods/mc-issue-reporter/` if static TOML config is used.

### Milestone 4: Local Docker Integration & Live Testing
* Wire `mc-ai-sidecar` into `deploy/local/docker-compose.yml` and `deploy/local/.env.example`.
* Build images (`make build`), drop `mc-core-*.jar` and `mc-issue-reporter-*.jar` into `deploy/local/modpack/server-only/`, run `make local-lock`, `make local-reload`, and `make local-restart`.
* Validate in-game on `mc-forge-local`:
  1. New issue creation $\rightarrow$ formatted GitHub issue appears + clickable link in chat.
  2. Paraphrased repeat `/issue` $\rightarrow$ caught immediately via write-through vector index, returns live status without creating a duplicate.
  3. Gameplay question `/issue` $\rightarrow$ politely redirects to `/ask`.
  4. Sidecar stopped $\rightarrow$ graceful fallback message with zero server lag/crash.

### Milestone 5: Hardening & Next-Phase Readiness
* Add `mc-ai-sidecar` to `deploy/prod/docker-compose.yml` and `deploy/prod/.env.example` for release after `main` merge.
* Reuse `mc-ai-sidecar`'s `db.py`, `embeddings.py`, `rate_limit.py`, and `APScheduler` directly when starting Milestone 1 of [minecraft_ai_guide_tdd.md](file:///home/wakaria/dev/minecraft-server/docs/dev/minecraft_ai_guide_tdd.md).

---

## 8. Resolved Decisions (v1)

1. **Standardized Issue & Server Data Format:** Every player-created issue uses a fixed Markdown template (Section 4.5) where Python deterministically renders the **Server & Player Data** table (reporter, dimension, biome, held item, health/mode, server version, timestamp) alongside the ADK-formatted summary and original quote. Duplicate matches follow the same compact server-data table in a follow-up comment (toggleable via `ISSUE_COMMENT_ON_DUPLICATE`).
2. **Target Repository:** Issues are created in **this same repository** (`minecraft-server`, configured via `GITHUB_REPO`). `ISSUE_INCLUDE_COORDS` defaults to `false` to avoid exposing player base coordinates.
3. **Mod Project Layout (`mc-core` Multi-Module):** Use a multi-module Gradle workspace under `projects/` with a shared library mod (`projects/mc-core/` $\rightarrow$ `mc-core.jar`) and independent feature mods (`projects/mc-issue-reporter/` $\rightarrow$ `mc-issue-reporter.jar`, and later `projects/mc-ai-guide/`). Shipping `mc-core.jar` as a Forge library mod avoids ShadowJar/remapping/classloader issues while sharing async HTTP (`sidecar/`), Minecraft chat rendering (`chat/`), and player snapshots (`player/`) across all custom mods—keeping `mc-ai-sidecar` 100% pure data.
