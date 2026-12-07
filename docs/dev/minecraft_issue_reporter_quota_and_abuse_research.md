---
title: Issue Reporter AI Quota, Rate Limiting & Duplicate Abuse Prevention Research
tags:
  - system-design
  - mc-ai-sidecar
  - mc-issue-reporter
  - rate-limiting
  - security
date_created: 2026-12-06
aliases:
  - Issue Reporter Quota Research
  - AI Sidecar Abuse Prevention
---

# Issue Reporter AI Quota, Rate Limiting & Duplicate Abuse Prevention Research

> [!note] Scope & Companion Docs
> Companion research to [[minecraft_issue_reporter_tdd]] and [[minecraft_ai_guide_tdd]]. Analyzes Gemini API cost exposure, duplicate-report abuse, and GitHub comment spam in `mc-ai-sidecar` + `mc-issue-reporter`, and proposes layered defense strategies.

---

## 1. Current Baseline & Identified Gaps

### What Is Already Enforced Today
- **Forge Mod (`mc-issue-reporter`):**
  - LuckPerms gate: `issuereporter.use` required for all `/issue` subcommands.
  - Message validation: `minMessageLength = 10`, `maxMessageLength = 500` in `mcissuereporter-common.toml`.
- **AI Sidecar (`mc-ai-sidecar`):**
  - Per-player cooldown (`ISSUE_COOLDOWN_SECONDS=60`) checked **before** hybrid search and Gemini triage (`service.py`).
  - Per-player daily creation cap (`ISSUE_DAILY_LIMIT=5` / 24h) and global hourly creation cap (`ISSUE_GLOBAL_HOURLY_LIMIT=20` / 1h) in `rate_limit.py`.

### Concrete Vulnerabilities in the Current Flow

| # | Gap | Current Code Location | Abuse / Cost Impact |
| :--- | :--- | :--- | :--- |
| **G1** | **Quotas checked *after* Gemini call** | `service.py` (`_handle_create_new`) | A player who already reached `5/24h`—or who spams gameplay questions (`NOT_AN_ISSUE`) or duplicates every 60s—still invokes Gemini up to **1,440 calls/day per player**. |
| **G2** | **No total AI request quota** | `rate_limit.py` | Only GitHub creations (`record_created`) are counted; `DUPLICATE_FOUND` and `NOT_AN_ISSUE` consume zero quota. |
| **G3** | **In-memory `TTLCache` resets on restart** | `rate_limit.py` | Restarting `mc-ai-sidecar` wipes all cooldowns and 24h player/global counts. |
| **G4** | **Repeated duplicate reports spam GitHub comments** | `service.py` (`_handle_duplicate`) | When `ISSUE_COMMENT_ON_DUPLICATE=true`, the same player reporting the same open issue `N` times posts `N` `"Additional Occurrence"` comments onto that GitHub issue. |
| **G5** | **No per-player in-flight concurrency guard** | `service.py` (`handle_report`) | Rapid parallel submissions can race past the cooldown check before `record_request` is recorded if multiple async requests overlap. |
| **G6** | **No zero-token short-circuits for obvious repeats** | `service.py` / `index.py` | Re-submitting identical text or near-identical duplicates still pays a full Gemini round-trip. |

> [!important] Core Principle
> **Every control intended to cap Gemini spend MUST execute before `IssueTriager.triage(...)`.** Controls placed after triage only protect GitHub write quotas, not AI token spend.

---

## 2. Target Multi-Layer Defense Pipeline

```mermaid
flowchart TD
    Req["POST /api/v1/issues\n(from mc-issue-reporter)"] --> L0["Layer 0: In-Flight Lock\n(1 active request per player_uuid)"]
    L0 -->|"Busy"| RejectBusy["429 / rate_limited\n(0 Gemini tokens)"]
    L0 --> L1["Layer 1: Pre-AI Cooldown & Quotas\n(SQLite-backed: cooldown + player daily AI cap + global hourly/daily AI cap)"]
    L1 -->|"Exceeded"| RejectQuota["rate_limited\n(0 Gemini tokens)"]
    L1 --> L2["Layer 2: Normalized Message Repeat Cache\n(SHA-256 of normalized raw_message, TTL 30m)"]
    L2 -->|"Cache Hit"| ReturnCached["Return cached outcome\n(0 Gemini tokens, 0 GH writes)"]
    L2 --> L3["Layer 3: Local Hybrid Search\n(fastembed + sqlite-vec cosine + FTS5)"]
    L3 --> L4{"Top open issue\ncosine distance <= 0.08?"}
    L4 -->|"Yes (Fast-Path Duplicate)"| DupHandler["Live GitHub Verification\n(0 Gemini tokens)"]
    L4 -->|"No"| Gemini["Layer 4: Gemini ADK Triage\n(record AI request in SQLite)"]
    Gemini -->|"NOT_AN_ISSUE"| NotIssue["Return /ask guidance\n(optional progressive cooldown)"]
    Gemini -->|"DUPLICATE_FOUND"| DupHandler
    Gemini -->|"CREATE_NEW"| CreateGate["Check GitHub Creation Quota\n(per-player daily + global hourly)"]
    CreateGate -->|"Allowed"| CreateGH["Create GitHub Issue\n+ Write-Through Index"]
    DupHandler --> CommentDedupe{"Player already commented\non this issue #N?"}
    CommentDedupe -->|"Yes (or per-issue cap hit)"| ReturnDupNoComment["Return live status + URL\n(skip duplicate comment)"]
    CommentDedupe -->|"No"| PostComment["Post 1 '+1' comment\n+ record (player_uuid, issue_number)"]
```

---

## 3. Detailed Strategy Catalog & Tradeoffs

### Strategy A: Pre-AI Quotas Backed by SQLite *(Recommended — Tier 1)*
Replace volatile `TTLCache`-only counters with SQLite tables inside the existing persistent `sidecar.db` (`SidecarDatabase`):

- **Four complementary caps (checked *before* Gemini):**
  1. **Per-player cooldown:** `ISSUE_COOLDOWN_SECONDS` (default `60s`, tunable to `120s` for stricter servers).
  2. **Per-player daily AI request quota:** `ISSUE_DAILY_REQUEST_LIMIT` (e.g., `10` requests / 24h) — counts *every* request reaching Gemini (`created`, `duplicate`, or `not_an_issue`).
  3. **Global hourly & daily AI request circuit breakers:** `ISSUE_GLOBAL_HOURLY_REQUEST_LIMIT` (e.g., `30` / 1h) and `ISSUE_GLOBAL_DAILY_REQUEST_LIMIT` (e.g., `100` / 24h) — hard ceiling on total Gemini spend even under coordinated multi-account spam.
  4. **Per-player daily GitHub creation cap:** Keep `ISSUE_DAILY_LIMIT` (e.g., `5` created issues / 24h) + `ISSUE_GLOBAL_HOURLY_LIMIT` (`20` / 1h) so GitHub stays clean even when players have remaining AI triage allowance.
- **Suggested SQLite table (`issue_usage_events`):**
  ```sql
  CREATE TABLE IF NOT EXISTS issue_usage_events (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      player_uuid TEXT NOT NULL,
      event_type TEXT NOT NULL,   -- 'ai_request' | 'issue_created' | 'not_an_issue'
      created_at REAL NOT NULL    -- Unix epoch seconds (UTC)
  );
  CREATE INDEX IF NOT EXISTS idx_usage_player_type_time
      ON issue_usage_events (player_uuid, event_type, created_at);
  CREATE INDEX IF NOT EXISTS idx_usage_type_time
      ON issue_usage_events (event_type, created_at);
  ```
- **Pros:** Survives restarts; deterministic hard upper bound on Gemini API calls; negligible latency (`< 1 ms` indexed SQLite queries); reuses existing WAL-mode `sidecar.db`; easily shared with future `/ask` quotas in [[minecraft_ai_guide_tdd]].
- **Cons:** Requires pruning rows older than 24h periodically (can hook into the existing 15-minute `APScheduler` job).

### Strategy B: Per-Player In-Flight Request Guard *(Recommended — Tier 1)*
Maintain an in-memory `set[str]` of active `player_uuid` values guarded inside `IssueReportService.handle_report` with a `try / finally` block.
- **Behavior:** If a player already has an in-flight `/issue` request, immediately return `outcome="rate_limited"` (`"Your previous report is still being processed."`).
- **Pros:** Eliminates double-submit races; ~10 lines of code; zero DB overhead.

### Strategy C: Duplicate-Issue Abuse & Comment Deduplication *(Recommended — Tier 1)*
Addresses the two distinct failure modes when players repeatedly submit duplicate issues:

1. **Prevent repeated "+1" comment spam on GitHub:**
   - Persist `(player_uuid, issue_number)` in `sidecar.db`:
     ```sql
     CREATE TABLE IF NOT EXISTS issue_duplicate_comments (
         player_uuid TEXT NOT NULL,
         issue_number INTEGER NOT NULL,
         commented_at REAL NOT NULL,
         PRIMARY KEY (player_uuid, issue_number)
     );
     ```
   - Before calling `github.create_comment(...)`, check whether `(player_uuid, issue_number)` already exists. If so, still return the live issue status and clickable link to the player, but **skip posting another comment**.
   - Optional companion cap: max `N` automated occurrence comments per GitHub issue per day (e.g., `ISSUE_MAX_DUPLICATE_COMMENTS_PER_ISSUE=5`) so a server-wide bug affecting 30 players doesn't flood one issue with 30 identical comments.
2. **Prevent repeated Gemini calls on duplicate spam:**
   - Covered by **Strategy A** (`ISSUE_DAILY_REQUEST_LIMIT` counts duplicates that invoke Gemini) + **Strategy D** (repeat cache) + **Strategy E** (high-similarity vector fast-path).

### Strategy D: Normalized Repeat-Message Cache *(Recommended — Tier 2)*
Hash `normalize(raw_message)` (lowercased, stripped, collapsed whitespace) + `category_hint` into an in-memory `TTLCache` (e.g., `ttl=1800` seconds, `maxsize=500`):
- **Scope options:**
  - *Per-player key `(player_uuid, msg_hash)`*: blocks a player re-pasting the same message after cooldown expires.
  - *Global key `msg_hash`* (for `duplicate` and `not_an_issue` outcomes only): if multiple players paste the exact same chat line, return the cached outcome with 0 Gemini calls.
- **Tradeoff:** Keep TTL short (15–30 min) so if an issue's live state changes on GitHub, players aren't served stale status for long (or cache only the `issue_number` pointer and still refresh live GitHub status).

### Strategy E: Local High-Similarity Vector Duplicate Fast-Path *(Optional — Tier 2)*
`github_issues_vec` in `db.py` already uses `distance_metric=cosine`, and `HybridIssueIndex.search(...)` returns `IssueSearchHit.vector_distance` (where `0.0` = identical, `distance = 1.0 - cosine_similarity`).
- **How it works:** If the top `open` candidate has `vector_distance <= threshold` (e.g., `0.08`, equivalent to cosine similarity `>= 0.92`), bypass Gemini completely and route straight to `_handle_duplicate(...)`.
- **Pros:** Zero Gemini tokens for obvious duplicates; drops response latency from ~1–2s to ~200ms.
- **Cons / Risk:** Cosine thresholds are model-dependent (`paraphrase-multilingual-MiniLM-L12-v2`). Set too loose (`> 0.15`), distinct bugs in the same mod/dimension risk false-positive merges.
- **Mitigation:** Start conservative (`<= 0.08`), log distance distributions on real player reports first, and make the threshold configurable (`ISSUE_FAST_DUPLICATE_MAX_DISTANCE`, default `0.0` = disabled until calibrated).

### Strategy F: Progressive Cooldown Penalty for `NOT_AN_ISSUE` Spam *(Optional — Tier 2)*
If a player receives consecutive `NOT_AN_ISSUE` outcomes within 24h (e.g., treating `/issue` as a chat bot), step up their cooldown:
- 1st `NOT_AN_ISSUE`: normal cooldown (`60s`)
- 2nd consecutive: `180s` (3 min)
- 3rd+ consecutive: `600s` (10 min)
- Resets automatically on a valid `created` / `duplicate` report or after 24h.

### Strategy G: Role-Based Quotas & Permission Overrides *(Optional — Tier 3)*
- **LuckPerms live kill-switch (already works today):**
  - Mute an abusive player with zero restart: `lp user <uuid_or_name> permission set issuereporter.use false`
- **Staff bypass / tiered limits (future enhancement):**
  - Register `issuereporter.bypass_limits` in `IssueReporterPermissions.java` (granted to `admin` / `owner`), pass a boolean `bypass_limits` flag in `IssueReportRequest`, and let staff test `/issue` freely without burning their personal cooldown (while still keeping global circuit breakers active).

### Strategy H: External Provider Hard Caps *(Zero-Code Operational Guardrail — Always Do)*
- Configure **Google AI Studio / GCP API quotas** (RPM / RPD caps and billing budget alerts) on the Gemini API key itself.
- Even if a sidecar bug or misconfiguration ever bypasses application quotas, the provider-level ceiling bounds worst-case spend.

---

## 4. Comparison Matrix

| Strategy | Cuts Gemini Spend? | Stops Duplicate Comment Spam? | Complexity | False-Positive Risk | Priority |
| :--- | :---: | :---: | :--- | :--- | :--- |
| **A. Pre-AI SQLite Quotas (Player + Global)** | High | Indirectly | Low | None | **P0 (Implement First)** |
| **B. Per-Player In-Flight Lock** | Low–Med | Low | Very Low | None | **P0 (Implement First)** |
| **C. `(player_uuid, issue_number)` Comment Dedupe** | No | **High** | Low | None | **P0 (Implement First)** |
| **H. Google AI Studio / GCP Budget & RPD Cap** | **Hard Cap** | No | None (Config) | None | **P0 (Configure Now)** |
| **D. Normalized Repeat-Message Cache** | Medium | High | Low | Very Low | **P1 (Next)** |
| **F. Progressive `NOT_AN_ISSUE` Cooldown** | Medium | No | Low | Low | **P1 (Optional)** |
| **E. Local Cosine-Distance Fast-Path** | Medium–High | No | Medium | Medium (needs tuning) | **P2 (Calibrate First)** |
| **G. LuckPerms Staff Bypass Node** | No (UX) | No | Low | None | **P2 (Nice-to-Have)** |

---

## 5. Recommended Defaults & Concrete Implementation Plan

> [!tip] Recommended Default Policy (Small–Medium Private Forge Server)
> | Environment Variable | Suggested Default | Purpose |
> | :--- | :--- | :--- |
> | `ISSUE_COOLDOWN_SECONDS` | `60` | Minimum wait between any two `/issue` commands per player. |
> | `ISSUE_DAILY_REQUEST_LIMIT` | `10` | Max total `/issue` calls reaching Gemini per player / 24h (all outcomes). |
> | `ISSUE_DAILY_LIMIT` | `5` | Max newly created GitHub issues per player / 24h. |
> | `ISSUE_GLOBAL_HOURLY_REQUEST_LIMIT` | `30` | Max Gemini triage calls server-wide / 1h. |
> | `ISSUE_GLOBAL_DAILY_REQUEST_LIMIT` | `100` | Max Gemini triage calls server-wide / 24h. |
> | `ISSUE_GLOBAL_HOURLY_LIMIT` | `20` | Max GitHub issues created server-wide / 1h. |
> | `ISSUE_MAX_DUPLICATE_COMMENTS_PER_ISSUE` | `5` | Max automated `"+1"` occurrence comments on a single GitHub issue (with max 1 per player). |

### Worst-Case Gemini Cost Math with These Defaults
- **Single abusive player:** capped at **10 Gemini calls / 24h** (down from 1,440/day previously — a **99.3% reduction**).
- **Coordinated server-wide spam:** capped at **30 calls / hour** and **100 calls / 24h** across the entire server.
- **Repeated duplicates by one player on issue `#N`:** at most **1 GitHub comment** ever posted for `(player_uuid, #N)` and **0 extra Gemini calls** on identical repeat text within cache TTL.

### Phased Rollout
1. **Phase 1 (Core Hardening — Milestone 5):**
   - Add `issue_usage_events` and `issue_duplicate_comments` tables to `mc-ai-sidecar/src/mc_ai_sidecar/db.py`.
   - Upgrade `SidecarRateLimiter` to read/write persistent quotas in SQLite, add pre-AI `check_ai_quota` / `record_ai_request`, and schedule 24h row cleanup in `IssueSyncScheduler`.
   - Move pre-AI quota checks + per-player in-flight lock to the top of `IssueReportService.handle_report(...)` before `self._triager.triage(...)`.
   - Gate `create_comment(...)` on `(player_uuid, issue_number)` uniqueness and per-issue comment cap.
   - Add normalized repeat-message `TTLCache` for zero-token repeat suppression.
   - Update `/issue help` in `IssueChatRenderer` (optional) to surface limits clearly to players.
2. **Phase 2 (Data-Driven Optimization):**
   - Log top-1 `vector_distance` on confirmed `DUPLICATE_FOUND` vs `CREATE_NEW` outcomes for 1–2 weeks.
   - Enable `ISSUE_FAST_DUPLICATE_MAX_DISTANCE` (Strategy E) once real distance separation is observed.
   - Reuse the same SQLite quota engine for `/ask` (`GuideBot`) when implementing [[minecraft_ai_guide_tdd]].
