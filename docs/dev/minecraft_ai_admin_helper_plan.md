# High-Level Implementation Plan (Milestones): In-Game AI Admin Helper (`/ai`)

> **Companion Documents:**
> - [minecraft_ai_admin_helper_nfr.md](./minecraft_ai_admin_helper_nfr.md) (Non-Functional Requirements)
> - [minecraft_ai_admin_helper_hld.md](./minecraft_ai_admin_helper_hld.md) (High-Level Design)
>
> **Strategy:** Vertical, independently testable milestones. Every milestone ends with something concrete running and verifiable on `local` before moving to the next layer.

---

## Milestone Dependency Map

```mermaid
flowchart LR
    M0["M0: Spikes & FRD"] --> M1["M1: Shared Foundation & CI"]
    M1 --> M2["M2: Terminal UI & Mod Shell"]
    M1 --> M3["M3: AI Sidecar & Basic Q&A"]
    M2 --> M3
    M3 --> M4["M4: Safety Engine & Plan Execution"]
    M4 --> M5["M5: Live Mod Tools Bridge"]
    M5 --> M6["M6: .mcai Plugins, Docs & Script Runner"]
    M5 --> M7["M7: Google Search & Web Taint"]
    M4 --> M8["M8: Signed History & Chunked /resume"]
    M6 --> M9["M9: E2E, ADK Evals & Prod Rollout (v1)"]
    M7 --> M9
    M8 --> M9
    M9 --> M10["M10 (Phase 2): Plugin Curator & Sub-Agents"]
```

*(Note: After M1, **M2** and **M3** can overlap; after M4/M5, **M6**, **M7**, and **M8** can be built in any order or in parallel.)*

---

## v1 Milestones

### Milestone 0 — Technical Spikes & Functional Spec (De-Risk First)
- **Goal:** Prove every risky technical assumption on the real setup and lock in exact UX/API details before writing production code.
- **Prerequisites:** Approved NFR & HLD (done).
- **Key Deliverables:**
  - Run the 4 spike groups from NFR §6 (#1–#17):
    1. *Forge & UI:* `jarJar` embedding of `mc-terminal-ui` inside `mc-ai-admin-cli`, client boot with `mc-core.jar` absent, dedicated-server no-op classloading, keyboard capture (`Shift+Tab`, arrows, digits) with installed mods, and Modern UI Markdown engine vs. bundled lightweight parser.
    2. *Server & Brigadier:* alias/namespace canonicalization, `EntitySelector` read-only target resolution + player UUID diffing, `/execute` behavior, `describe_command` coverage across installed mods, real player IP under WSL2/Docker/WireGuard, and whitelist state.
    3. *ADK 1.39.1 & Runner:* `GoogleSearchTool(bypass_multi_tools_limit=True)` metadata shape on search vs. non-search turns, `SkillToolset` subclassing + `process_llm_request` override, `LongRunningFunctionTool` pause/resume bridge within timeouts, `append_event` session resume, `AgentEvaluator` with mod tool doubles, `plugin.json` schema vendoring + reading `agentskills.io`, and `internal: true` runner isolation on WSL2.
    4. *Compliance & Billing:* Verify current Gemini paid-tier terms, Google Search grounding terms, and per-query pricing.
  - Write the **Functional Requirements Document (FRD)**: exact `/ai` CLI commands, wording, tool catalogue, chosen mod-side tool bridge design, and confirmation of NFR §5 defaults.
  - Export the initial Brigadier command-tree snapshot from `mc-forge-local` (e.g., `server/snapshots/brigadier-commands.json`).
- **Definition of Done:** All 17 checklist assumptions are proven (or adjusted), FRD is approved, and there are zero unknown blockers left.

---

### Milestone 1 — Shared Foundation & Build Plumbing
- **Goal:** Prepare shared Java/Python libraries and Docker/CI staging so new services and mods plug in cleanly without breaking `/issue`.
- **Prerequisites:** M0.
- **Key Deliverables:**
  - **`mods/mc-core`:** Generalize `SidecarConfig` and `SidecarHttpClient` (`ServiceEndpointConfig`, configurable auth header/scheme, `GET`/`POST`/`DELETE`, per-service timeout ceiling), keeping backwards compatibility for `mc-issue-reporter`.
  - **`mc-service-common`:** Extract shared Python plumbing (configurable token guard preserving `X-Sidecar-Token` for `mc-ai-sidecar`, base settings, `/health`, metadata-only logging, budget/rate-limit helpers) and switch `mc-ai-sidecar` to use it.
  - **Build & CI (`builder/images.py`, `ci/publish_images.py`, `.github/workflows/publish-images.yml`):** Add directory staging (`mc-service-common/`, `.mcai/`, Brigadier snapshot) and directory-prefix rebuild triggers.
- **Definition of Done:** Existing `mc-issue-reporter` and `mc-ai-sidecar` build, pass all unit/E2E tests, and work identically on `mc-forge-local`.

---

### Milestone 2 — Generic Terminal UI Mod (`mc-terminal-ui`) & Mod Shell
- **Goal:** Ship a working in-game terminal screen opened via `/ai` (admins only), packaged cleanly as one mandatory `server-client` jar.
- **Prerequisites:** M1.
- **Key Deliverables:**
  - **`mods/mc-terminal-ui`:** Standalone client-dist-guarded mod with zero network/AI code — scrollable never-paginated view, Markdown subset renderer, keyboard option selector (`Up`/`Down`/`Enter`/number keys), universal `§`/control-char stripping, link host display + click confirmation modal, and local UI preferences.
  - **`mods/mc-ai-admin-cli`:** `server-client` mod embedding `mc-terminal-ui` via Forge `jarJar`, declaring `mccore` with `side="SERVER"` in `mods.toml`, dist-isolating server code, checking LuckPerms `mcaiadmin.use` on `/ai`, and registering the versioned `SimpleChannel` protocol.
  - Stage jar in `deploy/local/modpack/server-client/` and update `modpack.lock.json`.
- **Definition of Done:** ModSync delivers the single jar to clients, clients boot cleanly without `mc-core.jar`, dedicated server boots cleanly without client classes, missing/mismatched clients are rejected on join, and `/ai` opens the terminal screen for authorized admins only.

---

### Milestone 3 — Isolated AI Sidecar (`mc-ai-admin-sidecar`) & End-to-End Q&A
- **Goal:** Connect the `/ai` terminal to a hardened `mc-ai-admin-sidecar` container so admins can have real, non-blocking conversations with Gemini.
- **Prerequisites:** M1, M2.
- **Key Deliverables:**
  - **`mc-ai-admin-sidecar`:** FastAPI + Google ADK 1.39.1 service using `gemini-3.5-flash-lite` (separate admin Gemini project), `InMemorySessionService` (30-min sliding idle TTL), persistent daily P4 token budgets (`200k` in / `30k` out per admin) in `/app/data`, `/api/v1/turns`, `/api/v1/sessions`, `/api/v1/status`, and `/health`.
  - **Docker Compose (`local` & `prod`):** Add `mc-ai-admin-sidecar` on dedicated `ai-admin-sidecar-net` (`mc` + `mc-ai-admin-sidecar` only, isolated from `mc-ai-sidecar`), hardened (`read_only`, `tmpfs /tmp`, `cap_drop: ALL`, `no-new-privileges`), plus `AI_ADMIN_SIDECAR_URL` / `AI_ADMIN_SIDECAR_TOKEN` on `mc`.
  - **Basic Turn Loop in `mc-ai-admin-cli`:** Async HTTP requests (zero tick lag), `"thinking..."` indicator, outbound/inbound secret scrubbing, Brigadier K2 check on example commands inside answers, `/new`, `/status` (with status bar), and `/exit`.
- **Definition of Done:** On `mc-forge-local`, an admin runs `/ai`, asks a question, receives a scrollable Markdown answer while server TPS stays untouched, and stopping `mc-ai-admin-sidecar` fails closed cleanly.

---

### Milestone 4 — Authoritative Safety Engine, Plan Execution & Mutation Log
- **Goal:** Let the AI safely propose and execute Minecraft/LuckPerms/Paradigm commands with full mod-side enforcement, confirmation, target re-checking, and 90-day auditing.
- **Prerequisites:** M3.
- **Key Deliverables:**
  - **Command Classifier & Policy (`mc-ai-admin-cli:server`):**
    - Brigadier parse, alias/namespace canonicalization, nested `/execute` & prefix-selector unwrapping, `>30` command cap (`Z2`), `deny > ask > allow`, static Tier 1/2/3 allowlist (default Tier 3 `"UNCLASSIFIED: impact unknown"`), argument escalation rules, target-only `{ip:N}` substitution + online/private-IP `ban-ip` guard.
    - Single shared `evaluatePlan()` function run on preview and re-run on the server tick right before execution (forcing re-confirmation and re-escalation if player UUIDs change or count thresholds are crossed, with `targetsShifted=true`).
  - **Confirmation & Modes:** Trusted mod-rendered previews (no AI markup, no clickable links), Tier 2 `[Allow]`/`[Deny]`, standalone queued Tier 3 `HIGH IMPACT WARNING` + mod-owned undo catalog + typed `confirm`/`cancel` (server rejects `ALLOW` on Tier 3), 60 s TTL, modes `ask`/`accept`/`auto` (`Shift+Tab` + `/settings`, `auto` ceiling, logout/server-restart reset), and static Tier 3 switch.
  - **Execution & Audit:** Sliced tick-safe execution under admin's `CommandSourceStack` (`S1`, re-checking `mcaiadmin.use`/online per slice), change/undo summaries (`Z3`), mod-written 90-day rotating gzip **Mutation Log (`A1`)**, and async post-classification `3.7` usage telemetry to `mc-ai-admin-sidecar`.
  - **Static Config Harness & Built-In Tools:** `server/mods/mcaiadmin/` (`configs/`, `schema.py`, `sync.py`, `test_sync.py`) + initial v1 human-written Python command-proposal tools (`T4`/`T6`, JSON schemas decoupled from ADK binding).
- **Definition of Done:** Admins can execute real Tier 2 and Tier 3 tasks end-to-end on `mc-forge-local`, all A1 entries log accurately, and adversarial JUnit tests cover S1, S5, S6, S7, canonicalization, escalation, target shifts, IP-ban guard, and Tier 3 switch OFF behavior.

---

### Milestone 5 — Live Server Tools (Mod Tool Bridge) & Data Minimization
- **Goal:** Give the AI safe, permission-checked read-only visibility into the live server so answers and plans are grounded in real state.
- **Prerequisites:** M4.
- **Key Deliverables:**
  - Implement the FRD-selected `ModToolBridgeAdapter` (with Z2 tool-loop step cap and S2/online re-checks on every callback).
  - Build mod-side Tier 1 tools with per-tool S8 permission checks: `describe_command` (live Brigadier tree + per-admin permission check), allowlisted read-only config reader (`owner`/`admin`), and safe Tier 1 command reads (`/list`, `/lp user ... info`, etc.).
  - Add `ToolVisibilityFilter` (hiding unauthorized tools from the model per admin permission snapshot) and A2 deterministic output minimization + free-text NBT stripping (books, lore, signs) + direct admin IP lookup display.
- **Definition of Done:** AI answers live server questions accurately, moderators cannot read admin-only configs through the AI (verified by JUnit + pytest), and large/sensitive tool outputs are safely reduced before leaving the JVM.

---

### Milestone 6 — `.mcai/` Plugin System, Layered Knowledge Index & Air-Gapped Script Runner
- **Goal:** Add user-authored `.mcai/` plugins, fast build-time FTS5 knowledge search, and isolated Python skill scripts.
- **Prerequisites:** M5.
- **Key Deliverables:**
  - **CI Plugin Validator & Baker:** Validate `plugin.json` against vendored `agent-plugins-spec` schema, path/symlink containment, `SKILL.md` frontmatter & cross-plugin skill-name uniqueness, `references/`/`assets/`/`scripts/` layout, `.py`-only + JSON arg schema, secret scan, and eval coverage. Build read-only SQLite FTS5 index (heading-chunked docs + Brigadier snapshot) and script SHA-256 manifest at image build time.
  - **`mc-ai-admin-sidecar` Adapters:** `McaiPluginLoader`, `KnowledgeLookupTools` (`search_knowledge` + `read_knowledge`, untrusted-data labeling), and `McaiSkillToolset` (`McaiRunSkillScriptTool` + Python-only `process_llm_request` override).
  - **`mc-script-runner`:** Separate minimal HTTP container (inline `/health`, no `mc-service-common`) on `script-runner-net` (`internal: true`, zero internet, zero secrets, baked RO scripts, fresh Python stdlib subprocesses, strict CPU/mem/PID/time/concurrency/stdout caps, returning SHA-256 provenance recorded in A1).
  - **Initial `.mcai/` Admin Plugin:** Core rules, server ops docs, and first skills/scripts.
- **Definition of Done:** AI retrieves accurate server knowledge from baked `.mcai/` docs without blowing token budgets, runs a skill script inside `mc-script-runner` (verified zero internet egress), and logs `(plugin, skill, script, sha256)` in the A1 mutation log.

---

### Milestone 7 — Google Search Grounding & Fail-Closed Web Taint
- **Goal:** Enable built-in Google Search grounding with airtight multi-step taint tracking and safe link handling.
- **Prerequisites:** M5.
- **Key Deliverables:**
  - **`WebGroundingAdapter`:** Wire `GoogleSearchTool(bypass_multi_tools_limit=True)` / `GoogleSearchAgentTool`, dynamic per-turn gating (`web_enabled` + `/web off`), multi-event/multi-hop aggregation of `web_used` (fail-closed on malformed metadata), queries, URLs, and search sub-agent token usage, plus atomic turn buffering/rollback on mid-turn abort/timeout.
  - **Mod & UI Taint Handling:** Sticky conversation taint flag, forced confirmation on Tier 2 in every mode when tainted, extra Tier 3 warning line, one-time first-web-use notice, source links vs. `"link from the AI (unverified)"` links, ban on links inside trusted plan/warning blocks, and accumulated conversation grounding queries/URLs written to A1.
- **Definition of Done:** Web-grounded answers show labeled source links, taint persists across multi-step tool loops and blocks Tier 2 auto-execution even in `auto` mode, `/web off` disables search for the conversation, and A1 logs queries and URLs.

---

### Milestone 8 — Client-Side Signed Transcripts, Chunked `/resume` & Local Settings
- **Goal:** Let admins save, browse, delete, and tamper-proof resume conversations from their own PC across restarts and idle drops.
- **Prerequisites:** M4 (plus M7 for persisting web-taint/grounding state).
- **Key Deliverables:**
  - **Server Signing & Verification:** Per-environment HMAC signing key (outside repo/static configs) with `key_id` rotation, signing every scrubbed/K2-validated turn and `/web off` toggle with `schema_version`, `conversation_id`, `admin_uuid`, genesis-to-tip `turn_hash_chain`, `web_tainted`, `web_disabled`, and accumulated grounding URLs.
  - **Chunked Transport (Both Directions):** C→S `ResumeStartPacket` + ≤ 24 KB `ResumeChunkPacket` framing, bounded streaming gzip (1 MB default uncompressed cap), single in-flight upload/admin, 10–15 s assembly timeout, logout cleanup, resume cooldown, prior ADK session eviction + pending-plan discard, and S→C chunked output with display cap + truncation footer.
  - **Client UX:** Local transcript store (90-day auto-prune on CLI open), `/list`, `/resume`, `/delete` (Yes/No with `No` preselected), and `/settings` (start mode, mode key, retention, UI preferences).
- **Definition of Done:** A > 32 KB multi-turn conversation saves locally, resumes cleanly after a server/sidecar restart preserving web taint and `/web off`, rejects tampered/wrong-owner/cross-env/zip-bomb/timed-out uploads cleanly in-CLI without disconnecting the admin, and passes JUnit + pytest coverage.

---

### Milestone 9 — E2E Suite, ADK Agent Evals & Production Rollout (`v1` Launch)
- **Goal:** Lock in automated quality/security gates, soak-test on `local`, and ship `v1` safely to `prod`.
- **Prerequisites:** M6, M7, M8.
- **Key Deliverables:**
  - **`mc-ai-admin-sidecar-e2e`:** Docker Compose E2E suite verifying end-to-end turn/tool/script/resume flows, zero GitHub secrets baked into the image, and zero internet egress from `mc-script-runner`.
  - **ADK Agent Eval Suite (`O6`, `T5`):** `*.evalset.json` cases (synthetic players/coords/IPs only, separate spending-capped Gemini project, `num_runs` repeats) gating on tool trajectory + normalized expected-output metric + adversarial cases (prompt injection, Tier 3 disable request, self-confirm), with LLM-judged metrics as trend reports, wired to CI on `.mcai/`/prompt/tool changes and weekly schedule.
  - **Local Soak & Production Release:** Verify emergency kill switches (`lp` revoke `mcaiadmin.use`, container stop), mutation-log rotation & backup exclusion, merge to `main`, publish `:prod` images, run `make prod-modpack`, confirm with ops, and roll out `cd deploy/prod && make update`.
- **Definition of Done:** All deterministic tests, E2E checks, and ADK evals pass in CI; `/ai` runs cleanly on `prod` with ModSync delivering the mod to all clients.

---

## Phase 2 Milestone (Post-v1, Separate Release)

### Milestone 10 — `mc-plugin-curator` & Plugin Sub-Agents
- **Goal:** Automate PR-gated plugin and knowledge evolution without ever giving `mc-ai-admin-sidecar` GitHub credentials.
- **Prerequisites:** M9 running in production + real `3.7` usage analytics data.
- **Key Deliverables:**
  - Standalone **`mc-plugin-curator`** daemon with its own PR-only GitHub credentials, mounting queue/analytics read-only.
  - Deterministic usage triggers (`T3`) + admin-confirmed CLI plugin requests (`X7`, queue/tool-count caps, web-taint labeling, never model-initiated).
  - Required CI path-restriction check (`.mcai/**` by default; optional explicit human-approved widening for `T1` tool+test+eval PRs) + `CODEOWNERS` enforcement + curator path-restriction tests.
  - Plugin-defined ADK sub-agents (`X10`, existing tool allowlist only) and optional extraction of `mc-ai-knowledge` when a second retrieval consumer (GuideBot) is built.
- **Definition of Done:** Curator opens clean PRs restricted to `.mcai/**`, CI rejects any out-of-bounds path, and humans review and merge all changes.
