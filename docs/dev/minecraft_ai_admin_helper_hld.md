# High-Level Design (HLD): In-Game AI Admin Helper (`/ai`)

> **Primary Input:** [minecraft_ai_admin_helper_nfr.md](./minecraft_ai_admin_helper_nfr.md)  
> **Companion Documents:**
> - [minecraft_ai_guide_tdd.md](./minecraft_ai_guide_tdd.md)
> - [minecraft_issue_reporter_tdd.md](./minecraft_issue_reporter_tdd.md)
> - [minecraft_ai_messaging_and_storage_tdd.md](./minecraft_ai_messaging_and_storage_tdd.md)
> - [minecraft_ai_doc_curator_tdd.md](./minecraft_ai_doc_curator_tdd.md)
> - [modsync_client_architecture.md](./modsync_client_architecture.md)
> - [mod_harness_architecture.md](./mod_harness_architecture.md)
>
> **Target Platform:** Minecraft Forge 1.20.1 (`server-client` mod `mc-ai-admin-cli` + Jar-in-Jar `mc-terminal-ui`; `server-only` `mc-core`) + Python 3.12 / FastAPI / Google ADK 1.39.1 (`mc-ai-admin-sidecar`, `mc-script-runner`)  
> **Interface:** Dedicated in-game terminal CLI opened via `/ai` (permission `mcaiadmin.use`)  
> **Status:** Draft High-Level Design (v1 + Phase 2 Seams), aligned to NFR revision 2026-12-13. Items marked `[Proposed Default]` follow NFR Section 5 defaults until owner confirmation; items marked `[Deferred to FRD/LLD]` are illustrative only.

---

## 1. Executive Summary & Scope

### 1.1 Architectural Goal
The **In-Game AI Admin Helper** enables Minecraft server administrators (`owner`, `admin`, and scoped `moderator` roles) to ask operational questions and execute administrative tasks in natural language from an in-game terminal CLI (`/ai`)—without leaving the game, using RCON, or memorizing Minecraft, LuckPerms, and Paradigm command syntax.

The architecture enforces a single foundational rule: **the AI service proposes; the Forge server mod disposes.** Reasoning, knowledge lookup, web grounding, and deterministic skill-script computation run in isolated Python containers. Parsing, permission checks, tier classification, target resolution, confirmation, execution, and audit logging happen exclusively inside the dedicated Forge server JVM under the invoking admin's own identity.

### 1.2 Design Scope & Boundaries
- **In Scope (this HLD):**
  - System context, trust boundaries, and component decomposition across Java Forge mods and Python services.
  - End-to-end runtime flows: conversational Q&A, mod-side tool bridge, skill script invocation, plan classification/confirmation/execution, and client-side transcript persistence/resume.
  - Security, confirmation, privacy/scrubbing, signing, and audit architectures.
  - Agent plugin (`.mcai/`), layered knowledge retrieval, and Google ADK 1.39.1 adapter boundaries.
  - Packaging (Forge Jar-in-Jar + ModSync), Docker Compose isolation, CI/CD build staging, observability, failure modes, and multi-layer verification.
  - Architectural seams for Phase 2 (`mc-plugin-curator`, plugin sub-agents) and deferred work (Code Mode, multi-provider LLM, ADK 2.x).
- **Out of Scope (next documents — FRD / LLD):**
  - Exact CLI command syntax, copy, and screen layouts.
  - Concrete tool catalogue, JSON parameter schemas, and system prompt wording.
  - Exact mod-side tool bridge transport mechanism (NFR §5 #10, Spike #13) and plan-correctness eval backend choice (snapshot vs. mod parser; NFR `O6`).
  - Byte-level Forge packet schemas and OpenAPI/Pydantic wire DTOs.
  - Concrete numeric thresholds tuned during implementation (argument-escalation thresholds, global token budget, web-query budget, tool-loop step cap, chunk/display/cooldown bounds; NFR §5 #12).
- **Hard Architectural Invariant (No Repo Mutation):** Neither `mc-ai-admin-cli`, `mc-ai-admin-sidecar`, nor `mc-script-runner` may ever read or modify the live `minecraft-server` repository. Only the separate Phase 2 `mc-plugin-curator` daemon holds PR-only GitHub credentials, restricted by CI and `CODEOWNERS` to `.mcai/**` by default (any future Phase 2 expansion to tool-code paths under `T1` requires an explicit human-approved repo and CI policy change).

### 1.3 Key Architectural Premises
| # | Premise | Design Consequence |
| :--- | :--- | :--- |
| 1 | **No RCON** | Commands execute in-process via Brigadier's dispatcher using the invoking admin's `CommandSourceStack` (S1). Target environment (`local` or `prod`) is implicit. |
| 2 | **Service proposes, mod disposes** | `mc-ai-admin-sidecar` emits answers and proposed command strings only; `mc-ai-admin-cli` parses (S7), classifies (S5), previews, confirms, and executes. |
| 3 | **Split by trust domain** | Admin traffic (`mc-ai-admin-sidecar`) is isolated from player-facing `/issue` & `/ask` (`mc-ai-sidecar`) with separate containers, networks, tokens, and Gemini projects (S4). |
| 4 | **No gateway / BFF in v1** | One internal caller (the Forge server) on private Docker networks; keep versioned APIs (`/api/v1/...`) and per-service token auth so a gateway can be introduced later if a second client, external access, or 4+ endpoints emerge. |
| 5 | **Shared libraries, not shared processes** | Extract `mc-service-common` (configurable token guard, base settings, `/health`, logging, rate-limit primitives) in v1; defer `mc-ai-knowledge` until a second retrieval/curator consumer exists. Never share secrets or feature policy. |
| 6 | **Two Forge mods in one `server-client` jar** | `mc-ai-admin-cli` (`server`, `client`, `net`) embeds the reusable `mc-terminal-ui` mod via Forge 1.20.1 `jarJar`. Delivered automatically by ModSync `server-client` sync; `mc-core` stays `server-only` (declared `side="SERVER"` in `mods.toml` and dist-isolated on clients). |
| 7 | **Google ADK behind a neutral API** | `mc-ai-admin-sidecar` uses Google ADK (pinned 1.39.1 matching `mc-ai-sidecar`), while the Forge↔service HTTP contract stays framework-neutral. |
| 8 | **Baked `.mcai/` agent plugins** | Rules, skills, docs, and skill scripts follow `agent-plugins-spec`, live in repo-root `.mcai/`, are validated by CI, and are baked read-only into images at build time (X1–X3). |

---

## 2. System Context & Trust Boundaries

The system spans **six distinct trust zones**. No single zone combines player-untrusted input, admin command execution, Gemini credentials, script execution, and GitHub write access.

```mermaid
flowchart TD
    subgraph Z1["Zone 1: Admin Minecraft Client (Untrusted)"]
        Admin["Admin Player"]
        TermUI["mc-terminal-ui (Generic Terminal Screen & Markdown)"]
        CliClient["mc-ai-admin-cli client+net (CLI Controller, Local Prefs, Signed Transcripts)"]
        Admin <--> TermUI
        TermUI <--> CliClient
    end

    subgraph Z2["Zone 2: Dedicated Forge Server (Authoritative Policy & Execution)"]
        CliServer["mc-ai-admin-cli server+net (Brigadier Parser, Classifier, Plan Engine, Scrubber, HMAC Signer, Mutation Log)"]
        McCore["mc-core server-only (Generalized Per-Service HTTP Client & Context)"]
        Brigadier["Forge Server / Brigadier / LuckPerms (Admin CommandSourceStack)"]
        StaticCfg["Baked Static Configs (server/mods/mcaiadmin/configs)"]
        MutLog["Mutation Log (90d rotated gzip, mod-written)"]
        CliServer <--> Brigadier
        CliServer --> McCore
        StaticCfg --> CliServer
        CliServer --> MutLog
    end

    subgraph Z3["Zone 3: Admin AI Service (Isolated Reasoning)"]
        AdminSidecar["mc-ai-admin-sidecar (FastAPI + ADK 1.39.1 + mc-service-common)"]
        BakedPlugins["Baked .mcai/ Plugins + SQLite FTS5 Index + Cmd Snapshot (RO)"]
        AgentData["Small Persistent Volume (P4 Daily Budgets + 3.7 Usage Events + Phase 2 Queue)"]
        AdminSidecar --> BakedPlugins
        AdminSidecar <--> AgentData
    end

    subgraph Z4["Zone 4: Air-Gapped Script Runner (internal: true, No Egress)"]
        ScriptRunner["mc-script-runner (Python stdlib subprocesses, no secrets)"]
        BakedScripts["Baked .mcai/ Skill Scripts + SHA-256 Manifest (RO)"]
        ScriptRunner --> BakedScripts
    end

    subgraph Z5["Zone 5: Peer Player-Facing AI (Separate Trust Domain)"]
        Sidecar["mc-ai-sidecar (/issue, /ask, GitHub App, separate Gemini key)"]
    end

    subgraph Z6["Zone 6: Phase 2 Plugin Curator (Separate Daemon)"]
        Curator["mc-plugin-curator (PR-only GitHub creds, .mcai/** CI guard)"]
    end

    subgraph Ext["External Services"]
        GeminiAdmin["Google Gemini API (Admin Project, Billing + Cap, Google Search Grounding)"]
        GitHub["GitHub Repository (Pull Requests Only)"]
    end

    CliClient <-->|"Forge SimpleChannel (Chunked Packets + Decisions)"| CliServer
    McCore <-->|"ai-admin-sidecar-net (HTTP /api/v1 + AI_ADMIN_SIDECAR_TOKEN)"| AdminSidecar
    McCore <-->|"default net (HTTP /api/v1 + AI_SIDECAR_TOKEN)"| Sidecar
    AdminSidecar <-->|"script-runner-net internal:true (plugin, skill, script, args)"| ScriptRunner
    AdminSidecar <-->|"HTTPS (Gemini SDK Only)"| GeminiAdmin
    Curator -->|"PRs to .mcai/** Only (default)"| GitHub
    AgentData -.->|"Phase 2 RO Mount: Queue & Aggregates"| Curator
```

### Trust Boundary Rules
1. **Client → Server (Untrusted → Authoritative):** The client displays UI, stores user preferences and local signed transcripts, and emits intent packets. The server re-checks `mcaiadmin.use` on every packet (S2), clamps modes to the server ceiling (`auto`), verifies transcript HMAC signatures before resuming (K14), and accepts plan decisions strictly via protocol packets bound to an active `planId` (never chat or commands).
2. **Server → `mc-ai-admin-sidecar` (Authoritative → Reasoning):** Only scrubbed, allowlisted, minimized data crosses outbound (A2). Every proposed command returned by the service is treated as untrusted text until parsed by Brigadier (S7), canonicalized, classified, escalated, and confirmed by the mod (S5).
3. **`mc-ai-admin-sidecar` → `mc-script-runner` (Egress-Capable → Air-Gapped):** The service sends only `(plugin, skill, script)` identifiers plus schema-validated JSON arguments—never raw Python code (X8). The runner has no internet route (`internal: true`), no secrets, and returns bounded untrusted stdout plus the executed file's SHA-256 digest (X9).
4. **`mc-ai-admin-sidecar` ↔ `mc-ai-sidecar` (Zero Shared State or Network Route):** Separate containers, images, Docker networks (`ai-admin-sidecar-net` vs. `default`), tokens, volumes, and Gemini billing projects. Neither has network reachability to, or credentials for, the other (S4, 3.5).

---

## 3. Component Architecture

### 3.1 Forge Mod Suite (`mods/`)

The Gradle multi-project workspace (`mods/settings.gradle`) expands from `[:mc-core, :mc-issue-reporter]` to include `:mc-terminal-ui` and `:mc-ai-admin-cli`.

```mermaid
flowchart LR
    subgraph ClientSide["Client Distribution (Minecraft Client — mc-core ABSENT)"]
        TUI["mc-terminal-ui (Screen Shell, Input, Scrollable View, Markdown Subset, Choice Selector, Safe-Text & Link Guard)"]
        CliC["mc-ai-admin-cli:client (CLI Commands, Shift+Tab Mode, Local Prefs, Signed Transcript Store, Trusted Block Builder)"]
        NetC["mc-ai-admin-cli:net (SimpleChannel, C->S & S->C Chunk Framing, Bounded Gzip)"]
        CliC --> TUI
        CliC <--> NetC
    end

    subgraph ServerSide["Dedicated Server Distribution (mc-forge-local / mc-forge-server)"]
        NetS["mc-ai-admin-cli:net (Packet Validation, Reassembly, Per-Admin Rate Limit)"]
        CliS["mc-ai-admin-cli:server (Auth Gate, Session Mgr, Brigadier Classifier, Plan/Queue Engine, Tool Bridge, Scrubber, Signer, Mutation Log)"]
        Core["mc-core server-only (Generalized ServiceEndpointConfig, HTTP Client, PlayerContextExtractor)"]
        NetS <--> CliS
        CliS --> Core
    end

    NetC <-->|"MC 1.20.1 Custom Payload (C-to-S <= 24 KB chunks, S-to-C chunked + capped)"| NetS
```

#### A. `mc-core` (Server-Only Library Mod — Prerequisite Refactor)
- **Current codebase limitations (`mods/mc-core`):**
  - `SidecarConfig.java` hardcodes `AI_SIDECAR_URL`, `AI_SIDECAR_TOKEN`, and `MAX_TIMEOUT_MS = 60_000`.
  - `SidecarHttpClient.java` hardcodes `TOKEN_HEADER = "X-Sidecar-Token"`, accepts only `SidecarConfig`, references `SidecarConfig.ENV_SIDECAR_URL` in error messages, and implements only `postJsonAsync`.
- **HLD refactor:**
  - Introduce a generalized `ServiceEndpointConfig` supporting arbitrary URL/token env var names, configurable auth header name/scheme (e.g., `X-Sidecar-Token` vs. `Authorization: Bearer` or service-specific token header), and configurable per-service timeout ceilings (for multi-step ADK turns, P2), keeping `SidecarConfig` as a thin backwards-compatible facade for `mc-issue-reporter`.
  - Generalize `SidecarHttpClient` (or introduce `ServiceHttpClient`) to accept `ServiceEndpointConfig`, emit configured auth headers and env-var diagnostics, and support `GET`, `POST`, and `DELETE` (`sendJsonAsync`) for turn execution, `/status`, analytics telemetry, and session teardown while preserving non-blocking `java.net.http.HttpClient` + `CompletableFuture` semantics (P1).
  - Reuse `PlayerContextExtractor` (supplying player identity and coordinates per A2).

#### B. `mc-terminal-ui` (Separate Reusable Mod, Embedded via Jar-in-Jar)
- **Packaging & Dist Safety:** Separate Gradle subproject (`mods/mc-terminal-ui`), bundled inside `mc-ai-admin-cli.jar` via Forge 1.20.1 `jarJar`. All client GUI classes are strictly isolated behind client-dist guards so it loads as a clean no-op on dedicated servers. Future mods (`/issue`, `/ask`) can also embed it via `jarJar` (Forge deduplicates by version range).
- **Strict Domain Boundary:** Contains **zero networking code** and **zero knowledge** of AI models, plans, tiers, confirmation semantics, or transcripts. It renders an ordered stream of scrollable, never-paginated (O4) blocks handed to it by a host mod:
  1. **Untrusted Text Blocks (`[Proposed Default]` Markdown Subset, K8):** Renders bold, italic, strikethrough, headings, lists, quotes, inline code, code blocks, and links; flattens tables to label/value lines; ignores images. Sits in a visually labeled AI-output region separated from proposed plans and carries source labels from K1.
  2. **Trusted Structured Blocks (S6):** Styled panels, plan previews, `HIGH IMPACT WARNING` banners, key-value summaries, selectable server-parsed command chips (insert-into-prompt only, never auto-execute; K2), and keyboard-driven choice prompts (`Up`/`Down`/`Enter`/number keys). Model output can never emit or mimic these blocks. **Model-written plan effect/commentary text inside a preview is visually labeled as secondary (`3.2 rule 6`, `K10`).**
- **Universal Safe-Text Neutralization (S6, K8):** Strips/neutralizes Minecraft `§` formatting codes, obfuscation styles (`§k`), and control characters across **both** Untrusted Text Blocks **and** any untrusted/dynamic text fields (player names, item names, command arguments, model commentary) rendered inside Trusted Structured Blocks.
- **Link Safeguards (K9, Decision 73):**
  - *Agreed:* Distinguishes **grounding source links** (labeled as sources) from **model-written links** (labeled `"link from the AI (unverified)"`), both clickable.
  - *Safeguards (`[Proposed Default]`):* Accepts only `http`/`https`; displays the real hostname next to every link label; shows full URL on hover; opens a confirmation modal displaying the full URL before launching the browser; never auto-fetches or previews URLs; **clickable links are strictly prohibited inside plan previews, warnings, and decision options**.
- **Local UI Preferences:** Owns non-security presentation preferences (prompt style, output width, status-line visibility, UI key bindings) stored in its own client config file.

#### C. `mc-ai-admin-cli` (`server-client` Mandatory Mod)
Single jar with three internal packages so client and server protocol versions cannot drift:
- **Client-Side Dist Isolation for `server-only` `mc-core`:** Because `mc-ai-admin-cli.jar` is synced to every Minecraft client via ModSync `server-client` while `mc-core.jar` stays `server-only` (absent on clients), `mc-ai-admin-cli`'s `META-INF/mods.toml` MUST declare `mccore` with `side="SERVER"`, and all `server` package wiring referencing `com.intelligentraji.mccore.*` MUST be strictly isolated behind `Dist.DEDICATED_SERVER` classloading guards so `@Mod`, `client`, and `net` classes never trigger client-side JVM class verification of `mc-core` types.

| Package | Primary Modules | Key Responsibilities |
| :--- | :--- | :--- |
| **`net`** | Protocol Registry, Chunked Transfer Framing, Payload Codecs | Versioned `SimpleChannel` handshake (mismatched/missing clients rejected on join). **Multi-chunk framing in both directions (3.9, K14):** C→S chunked upload framing (≤ 24 KB chunks, transfer ID, index/total, bounded streaming gzip, 1 MB default uncompressed cap, single in-flight upload/admin, 10–15 s assembly timeout, immediate cleanup on timeout/logout, per-admin resume cooldown); S→C chunked output framing with display payload cap and clean truncation footer (O4, 3.9). |
| **`client`** | CLI Controller, Local Settings, Transcript Store, Block Builder | Opens CLI on `/ai` (server-authorized). Handles CLI commands locally (`/settings`, `/status`, `/web`, `/new`, `/list`, `/resume`, `/delete`, `/exit` — no `--` flags; unknown `/...` errors locally). Cycles mode via `Shift+Tab`. Recognizes whole-input `confirm`/`cancel` (case-insensitive) only while a plan is pending and converts them into `PlanDecisionPacket`. Displays one-time notice the first time web grounding is used in a conversation (K9). Stores client prefs (start mode default `accept`, mode key, 90-day transcript retention) and signed transcripts locally under the game directory; prunes expired files on CLI open; interactive Up/Down/Enter picker for `/list` (start time, last activity, short title from first message, taint marker — `[Proposed Default]` §5 #1), `/resume`, and `/delete` (Yes/No confirmation with `No` preselected — `[Proposed Default]` §5 #1). Builds trusted plan preview and `HIGH IMPACT WARNING` blocks from server-sent structured packets. |
| **`server`** | Auth Gate, Session Mgr, Policy Classifier, Plan Engine, Tool Bridge, Scrubber, Signer, Mutation Log | Enforces all security, safety, privacy, and audit invariants (Sections 4–6). |

---

### 3.2 Python Services & Shared Libraries

```mermaid
flowchart TD
    subgraph Common["mc-service-common (Shared Python Library — v1)"]
        AuthLib["Configurable Token Guard (Header/Scheme)"]
        CfgLib["Base Pydantic Settings"]
        HealthLib["/health Router & Metadata Logging"]
        RateLib["Budget & Rate-Limit Primitives"]
    end

    subgraph AdminSvc["mc-ai-admin-sidecar (FastAPI + Google ADK 1.39.1)"]
        API["FastAPI /api/v1 Routes (turns, tool-results, sessions, status, analytics)"]
        Budget["P4 Budget & Quota Manager (200k in / 30k out / web-query / global)"]
        SessionMap["ConversationSessionMapper (InMemorySessionService + 30m TTL + Resume)"]
        PluginLoad["McaiPluginLoader (Baked .mcai/ Rules, Skills, Docs, Audience)"]
        BuiltInTools["Built-in Command-Proposal Tools (Human Python + JSON Schemas, T4/T6)"]
        Knowledge["KnowledgeLookupTools (SQLite FTS5 over Docs + Cmd Snapshot)"]
        SkillAdapter["McaiSkillToolset (Replaces RunSkillScriptTool -> Runner RPC)"]
        PolicyPlug["ServicePolicyPlugin & ToolVisibilityFilter (ADK BasePlugin + S8 tool_filter + Step Cap)"]
        Bridge["ModToolBridgeAdapter (Illustrative: LongRunningFunctionTool — FRD/Spike #13)"]
        Grounding["WebGroundingAdapter (GoogleSearchAgentTool + Fail-Closed web_used)"]
        Analytics["UsageAnalyticsRecorder (Post-Classification Mod Events Only, 3.7)"]

        API --> Budget
        API --> SessionMap
        API --> PolicyPlug
        SessionMap --> Bridge
        PolicyPlug --> PluginLoad
        PluginLoad --> Knowledge
        PluginLoad --> SkillAdapter
        PolicyPlug --> BuiltInTools
        SessionMap --> Grounding
        API --> Analytics
    end

    subgraph RunnerSvc["mc-script-runner (Minimal HTTP — Air-Gapped, No mc-service-common)"]
        Dispatch["Allowlist Dispatcher + Inline /health (plugin, skill, script + JSON Schema Validation)"]
        Subproc["Isolated Python Subprocess Executor (stdlib only, tmpfs noexec, CPU/mem/time/out caps)"]
        Manifest["Baked .mcai/ Scripts + SHA-256 Manifest (RO)"]
        Dispatch --> Manifest
        Dispatch --> Subproc
    end

    AdminSvc --> Common
    SkillAdapter <-->|"script-runner-net internal:true (ID + validated JSON args)"| Dispatch
```

#### A. `mc-service-common` (Shared Plumbing Library — Extracted in v1)
- Contains strictly cross-service plumbing: constant-time **configurable token guard** (supporting both `X-Sidecar-Token` for `mc-ai-sidecar` backwards compatibility and the configured header/scheme for `mc-ai-admin-sidecar`), base Pydantic settings helpers, `/health` router builder, metadata-only structured logging configuration, and reusable rate-limit/counter abstractions.
- Consumed by `mc-ai-sidecar` and `mc-ai-admin-sidecar` (not `mc-script-runner`, keeping the air-gapped runner minimal with zero shared dependencies). Holds no secrets, no prompt templates, and no domain policy.

#### B. `mc-ai-admin-sidecar` (Admin Reasoning Service)
- **Framework-Neutral API Surface (`/api/v1/...`):** Exposes versioned JSON endpoints for starting/continuing a turn, returning mod-side tool results (if pause/resume bridge is chosen in FRD), creating/resuming/dropping a session, querying `/status` (budget remaining, plugin bundle version, context size estimate), and ingesting post-classification `3.7` usage telemetry from the mod. The Forge mod never sees ADK-specific event or session types.
- **Built-In Command-Proposal Tools (v1 — Agreed Decision 7, `T4`, `T6`):**
  - Human-written, typed, pytest-tested Python functions with explicit JSON parameter schemas **decoupled from ADK binding** (preserving the NFR §7.1 Code Mode seam).
  - Return command strings only (`T4`); the Forge mod always re-parses and re-classifies every command, so no tool can raise or bypass its tier.
  - Strictly separated (`T6`) from static `.mcai/` markdown knowledge and Phase 2 PR-curated tools.
- **Model & Provider Boundary:** Configured for `gemini-3.5-flash-lite` by default (`ADMIN_GEMINI_MODEL`, O5) against a dedicated Gemini project with billing enabled and a hard spending cap. Gemini-specific logic is isolated to model setup, `WebGroundingAdapter`, and token usage extraction to keep future multi-provider migration cheap (§10.4).
- **ADK 1.39.1 Integration & Adapter Boundary (`[Proposed Default]` adapters per NFR 3.11 / Decision 66):**

| System Concept | ADK 1.39.1 Capability (Verified) | HLD Architecture Decision |
| :--- | :--- | :--- |
| Tiers, modes, `deny`/`ask`/`allow`, ceiling, Tier 3 switch | None | **Mod-only (Decision 65).** Never sent to or enforced by ADK (optional read-only digest of denied command roots may inform the prompt, never as enforcement). |
| User confirmation | `FunctionTool(require_confirmation=...)` (experimental) | **Not used.** Confirmation exists exclusively in `mc-ai-admin-cli` via packets bound to `planId`. |
| Tool visibility per role (S8) | Toolset `tool_filter` / `get_tools(readonly_context)` | **`ToolVisibilityFilter`:** Mod passes invoking admin's permission snapshot per request; filter hides unauthorized mod tools from the model (mod still enforces S8 on execution). |
| Service-side guards (X8, Z2) | `BasePlugin` (`before_tool_callback`) | **`ServicePolicyPlugin`:** Enforces tool-loop step cap (Z2) and script-invocation guardrails (X8). |
| Mod-side tools (`describe_command`, config reader, Tier 1 reads) | `LongRunningFunctionTool` (one candidate) | **`ModToolBridgeAdapter` `[Deferred to FRD & Spike #13, NFR §5 #10]`:** Illustratively uses `LongRunningFunctionTool` pause/resume so the mod checks S8/S1, executes, scrubs/minimizes, and returns results. Exact mechanism decided in FRD. |
| Skills & scripts (X8) | `SkillToolset` (experimental; built-in `RunSkillScriptTool` sends self-extracting blobs to `BaseCodeExecutor` without `.py` timeouts; `process_llm_request` injects a bash-referencing instruction) | **`McaiSkillToolset`:** Subclasses `SkillToolset`; replaces `RunSkillScriptTool` with `McaiRunSkillScriptTool` (no `BaseCodeExecutor`, `.py`-only, dispatches `(plugin, skill, script, args)` to `mc-script-runner`); overrides `process_llm_request()` to replace ADK's bash-referencing system prompt with a Python-only instruction; ignores skill `allowed-tools` (CI warns). |
| Conversations (K4, K11, K14) | `InMemorySessionService` (`user_id`, `session_id`, `append_event`) | **`ConversationSessionMapper`:** Maps `user_id = admin_uuid`, `session_id = conversation_id`; no per-conversation turn/token cap (bounded by P4 & context window); evicts prior active session before `create_session` + `append_event` on verified transcript resume; drops on 30-min sliding TTL or logout; buffers in-flight turn events and commits atomically on clean completion so mid-turn aborts never leave un-tainted web content in session memory. |
| Web grounding (K9, K10) | `GoogleSearchTool(bypass_multi_tools_limit=True)` → `GoogleSearchAgentTool` (required in ADK 1.39.1 to coexist with function tools; propagates `temp:_adk_grounding_metadata` per invocation) | **`WebGroundingAdapter`:** Uses `GoogleSearchTool(bypass_multi_tools_limit=True)` / `GoogleSearchAgentTool`; dynamically omits/gates search tool per turn when global `web_enabled` is false or conversation `web_disabled` (`/web off`) is true; **aggregates** `web_used` (logical OR, fail-closed on malformed/erroring metadata), grounding queries, source URLs, and search sub-agent token usage across **all** model events and search invocations in a turn (including across tool-bridge hops). |
| Agent plugins (`.mcai/`) | None (`BasePlugin` is a runtime hook) | **`McaiPluginLoader`:** Loads baked `McaiPlugin` packages matching `audience == "admin-agent"`; builds core instructions from rules and registers skills/docs. |

> [!NOTE] Terminology Separation (NFR 3.11)
> Keep our concepts distinct from ADK terms in code and docs: **`McaiPlugin`** (`.mcai/` bundle) vs. **ADK `BasePlugin`** (runtime hook); **mod confirmation** vs. ADK `ToolConfirmation`; **`allow` rule** vs. skill `allowed-tools` (ignored); **conversation** vs. ADK session; **mod-side/service tools** vs. ADK function tools.

#### C. `mc-script-runner` (Air-Gapped Script Executor)
- **Zero-Code-Over-the-Wire (Agreed):** Accepts only `{"plugin": ..., "skill": ..., "script": ..., "args": {...}}` from `mc-ai-admin-sidecar` and exposes a minimal inline `/health` route (no `mc-service-common` dependency).
- **Execution Model (`[Proposed Default]` limits, NFR §5 #5 & X8):** Validates `(plugin, skill, script)` against the build-time manifest (rejecting unknown IDs, symlinks/traversal, and `.sh`/`.bash`), validates `args` against the script's JSON schema, and spawns a fresh Python 3.12 subprocess (stdlib only, `cwd` scoped to the skill folder so sibling helpers import cleanly).
- **Resource & Isolation Envelope:** Runs on `script-runner-net` (`internal: true`), non-root, read-only rootfs, memory-backed `/tmp` (`noexec,nosuid,nodev`), `cap_drop: ALL`, `no-new-privileges`, empty environment (no secrets), bounded concurrency semaphore, CPU/memory/PID/wall-time limits, and hard stdout/stderr byte cap. Returns bounded untrusted output + verified SHA-256 hash of the executed script (X9). *(Optional FRD/LLD enhancement from NFR §5 #5: adapter may store large script outputs under a handle referenced by the plan step so the model does not copy hundreds of commands.)*

#### D. `mc-plugin-curator` (Phase 2 Daemon — `[Proposed Default]` scope X7, X10, T1–T3)
- Standalone container holding PR-only GitHub credentials (completely absent from `mc-ai-admin-sidecar`), mounting `mc-ai-admin-sidecar`'s `/app/data` **read-only** (or reading via a dedicated read-only queue volume).
- Consumes two strictly vetted inputs (never raw conversation transcripts):
  1. Deterministic usage-pattern triggers from `mc-ai-admin-sidecar`'s post-classification `3.7` analytics (e.g., ≥ N occurrences across M days, `T3`), and
  2. Explicit admin-confirmed plugin update requests (confirmed like a Tier 2 action in the CLI; never self-initiated by the model, `X7`).
- Enforces **queue size and tool-count caps** (`T3`, `X7`) and **labels any request derived from a web-tainted conversation** (`X7`). *(Phase 2 LLD hardening option: mod-HMAC attestation on admin-confirmed requests so a compromised `mc-ai-admin-sidecar` cannot forge them.)*
- Creates a branch and opens a PR (never merges or pushes to `main`). By default, a required CI check fails any curator PR touching paths outside `.mcai/**` (`CODEOWNERS` enforces human review). If Phase 2 explicitly widens CI policy to agreed tool paths (`T1`, Decision 7), the curator may also draft human-reviewed tool code + pytest tests + ADK eval cases through the same PR gate.

---

## 4. End-to-End Runtime Flows

### 4.1 Conversational Turn, Tool Bridge, Skill Script & Plan Execution

*(Note: The `TurnPaused` / `POST /api/v1/turns/{id}/tool-results` interaction below is `[Illustrative — Exact Mod-Side Tool Bridge Deferred to FRD & Spike #13, NFR §5 #10]`.)*

```mermaid
sequenceDiagram
    participant A as Admin (mc-terminal-ui + cli-client)
    participant S as Forge Server (cli-server + mc-core)
    participant G as mc-ai-admin-sidecar (FastAPI + ADK)
    participant R as mc-script-runner (internal-only)
    participant L as Google Gemini API

    A->>S: PromptPacket (conversationId, text)
    S->>S: Verify mcaiadmin.use (S2), extract context+coords+perms (S8), scrub secrets & tokenize IPs to ip-handles (A2)
    S-->>A: StatusPacket ("thinking...")
    S->>G: Async POST /api/v1/turns (conversationId, web_allowed, perm_snapshot, text)

    Note over G: Buffer turn events in memory and commit to ADK session atomically only on clean completion (K10)

    loop Bounded Tool Loop (Z2 step cap, accumulate web_used, queries, URLs & tokens across ALL events)
        G->>L: ADK Step (Core Prompt + Session + Tools + gated GoogleSearchAgentTool if web_allowed)
        alt Mod-Side Tool Requested (describe_command / config reader / Tier 1 read)
            L-->>G: Tool Call (LongRunningFunctionTool — illustrative)
            G-->>S: TurnPaused (tool_requests, web_used_so_far, sources_so_far)
            S->>S: Re-check mcaiadmin.use (S2) + online/active conv + S8 tool perm / S5 Tier 1 check
            S->>S: Execute on ServerThread as Admin (S1), minimize, strip free-text NBT, scrub & tokenize IPs (A2)
            S->>G: Async POST /api/v1/turns/{id}/tool-results
        else Skill Script Requested (X8)
            L-->>G: run_skill_script(skill, script, args)
            G->>G: ServicePolicyPlugin + JSON arg schema check
            G->>R: POST /execute (plugin, skill, script, args)
            R-->>G: Bounded stdout + SHA-256 hash (X9)
        else Knowledge Lookup (X5)
            L-->>G: search_knowledge / read_knowledge
            G->>G: Query baked SQLite FTS5 (RO) and return labeled untrusted data
        end
    end

    L-->>G: Final Model Event
    G->>G: Finalize aggregated web_used (fail-closed) + sources + P4 budget, then commit buffered turn to session
    G-->>S: TurnCompleted (answer, proposed_commands, web_used, sources, script_provenance)

    Note over S: On mid-turn abort or timeout, G rolls back uncommitted events and S fails closed if web_used_so_far was true
    S->>S: 1) Scrub output secrets (A2)  2) Validate commands in answer via Brigadier (K2)
    S->>S: 3) Update sticky web_taint & accumulated conv grounding queries/URLs (K10, A1)
    S->>S: 4) Sign scrubbed/validated turn (HMAC + key_id + rolling turn_hash_chain, K14)
    S->>S: 5) Parse proposed plan (S7), canonicalize aliases/namespaces, unwrap execute chains & prefix selectors
    S->>S: 6) Substitute ip-handles ONLY in parsed target arg of top-level ban-ip/pardon-ip, re-parse + IP-ban guard (A2, 3.2r10)
    S->>S: 7) Classify Tiers 1/2/3 + Argument Escalation + resolve targets on ServerThread (3.2)
    S->>G: Async fire-and-forget POST /api/v1/analytics/usage (normalized pattern, admin, time, tier — 3.7)

    alt Answer Only (or Tier 1 Only)
        S-->>A: TurnRenderPacket (signed turn, answer blocks, one-time web notice if first taint, status)
    else Auto-Approved Mutating Plan (Tier 2 or Switch-OFF Tier 3, NOT web-tainted)
        S->>S: Re-check mcaiadmin.use (S2) + online, resolve/execute first slice atomically on ServerThread (re-prompt if targets shift)
        S->>S: Execute remaining slices (re-checking S2/online per slice) and write A1 Mutation Log (with conv web sources & script hashes)
        S-->>A: TurnRenderPacket + ExecutionResultPacket (HIGH IMPACT WARNING if Tier 3 Switch OFF + changes + undo hint, Z3)
    else Confirmation Required (Tier 2 or Standalone Tier 3 Queue)
        S->>S: Store PendingPlan (planId, 60s TTL, Z1) + mod-owned Tier 3 warning/undo catalog
        S-->>A: PlanPreviewPacket (signed turn + trusted structured block, no links, model effect labeled secondary)
        A->>S: PlanDecisionPacket (planId, ALLOW / CONFIRM / DENY / CANCEL)
        alt DENY or CANCEL (or Expired / Logout)
            S->>S: Discard pending plan & any remaining Tier 3 queue, then write A1 Mutation Log
            S-->>A: PlanCancelledPacket
        else ALLOW (Tier 2 only) or CONFIRM (Tier 2 or Tier 3)
            S->>S: Verify mcaiadmin.use (S2), owner, planId, non-expired, verb allowed for tier, then re-resolve targets on ServerThread
            alt Targets Shifted (Count Threshold Crossed or Player UUID Set Changed)
                S->>S: Re-run Argument Escalation and mint new planId (promote to standalone Tier 3 if escalated)
                S-->>A: PlanPreviewPacket (updated targets + re-confirm prompt)
            else Targets Valid
                S->>S: Execute sliced on ServerThread as Admin (S1, P1, re-check S2/online per slice) and write A1 Mutation Log
                S-->>A: ExecutionResultPacket (changes + undo hint, Z3)
            end
        end
    end
```

### 4.2 Plan Classification, Confirmation & Queue State Machine

```mermaid
stateDiagram-v2
    [*] --> Parsed: Brigadier Parse (S7) + Canonicalize Aliases & Namespaces + Unwrap Nested execute & Prefix Selectors + Target-Only IP-Handle Substitution
    Parsed --> Rejected: Parse Error / Over 30 Commands (Z2) / Root is ai / Matches deny (incl. inside execute) / Offline or Private IP ban
    Rejected --> LoggedRefused: Write A1 Mutation Log (if mutating)
    LoggedRefused --> [*]

    Parsed --> Escalated: Run Static Tier Allowlist (default Tier 3) + Argument Escalation (upward only) + ask Rules
    Escalated --> Tier1Auto: All Commands Tier 1 AND None Match ask
    Tier1Auto --> Executed: Run Immediately as Admin (S1)
    Executed --> [*]

    Escalated --> ClassifiedMutating: Contains Tier 2 or Tier 3 Commands (Mixed T1+T2 = single T2 plan, Mixed T2+T3 or multi-T3 = ordered queue with each T3 standalone)

    ClassifiedMutating --> Tier3Item: Next Item is Tier 3 (isTier3=true, standalone 1-command plan)
    ClassifiedMutating --> Tier2ModeCheck: Next Item is Tier 2 (isTier3=false, up to 30 commands)

    Tier3Item --> Tier2ModeCheck: Static Tier 3 Switch OFF (keep isTier3=true so WARNING still prints & queue discard still applies)
    Tier3Item --> PendingTier3: Static Tier 3 Switch ON (Default — always confirm + HIGH IMPACT WARNING)

    Tier2ModeCheck --> ReResolve: NOT web-tainted AND NOT targetsShifted AND ((accept — ALL match allow & NONE match ask) OR (auto — NONE match ask))
    Tier2ModeCheck --> PendingTier2: ask mode OR mode rule requires confirmation OR web-tainted (K10) OR targetsShifted (show HIGH IMPACT WARNING if isTier3)

    PendingTier2 --> ReResolve: DecisionPacket (ALLOW or CONFIRM)
    PendingTier2 --> Cancelled: DecisionPacket (DENY or CANCEL) — discard remaining queue
    PendingTier2 --> Expired: 60s TTL (Z1) or Logout — discard remaining queue

    PendingTier3 --> ReResolve: DecisionPacket (typed confirm ONLY, reject ALLOW)
    PendingTier3 --> Cancelled: DecisionPacket (typed cancel) — discard remaining queue
    PendingTier3 --> Expired: 60s TTL (Z1) or Logout — discard remaining queue

    ReResolve --> Escalated: Targets Shifted (count threshold crossed or player UUID set changed) — set targetsShifted=true, re-classify, mint new planId (may escalate T2 to T3)
    ReResolve --> Executing: Targets Valid & S2 + Online Re-Verified

    Executing --> Completed: Sliced ServerThread Execution (P1, S1, S2/online per slice) + A1 Log (+ WARNING if isTier3 & Switch OFF)
    Completed --> ClassifiedMutating: More items remaining in ordered queue
    Completed --> [*]: Queue Empty

    Cancelled --> LoggedOutcome: Write A1 Mutation Log
    Expired --> LoggedOutcome: Write A1 Mutation Log
    LoggedOutcome --> [*]
```

### 4.3 Client-Side Transcript Persistence & Chunked Resume Flow (K14)

```mermaid
sequenceDiagram
    participant A as Admin (mc-ai-admin-cli client)
    participant S as Forge Server (mc-ai-admin-cli server)
    participant G as mc-ai-admin-sidecar (ADK Sessions)

    Note over A: Local transcripts under game dir (90d auto-prune on CLI open, /list /resume /delete with No-preselected confirm)
    A->>A: Admin runs /resume and selects transcript via Up/Down/Enter
    A->>S: ResumeStartPacket (transferId, totalChunks, compression=gzip, declaredSize)
    S->>S: Check mcaiadmin.use (S2), resume cooldown, single in-flight upload/admin, max uncompressed <= 1 MB

    loop Each Chunk (<= 24 KB C-to-S, <= 32,767 B MC limit)
        A->>S: ResumeChunkPacket (transferId, chunkIndex, bytes)
        S->>S: Bounded streaming gunzip + byte cap + 10-15s assembly timer (buffer freed on timeout/logout)
    end

    alt Oversized / Timed Out / Corrupted / Invalid Signature or Chain / Wrong Owner or Env
        S->>S: Discard assembly buffer immediately
        S-->>A: ErrorNoticePacket (clean in-CLI message, NEVER disconnect player)
    else Valid Transcript
        S->>S: Verify full HMAC chain from genesis (schema_version, key_id, conversationId, adminUuid, turn_hash_chain, web_tainted, web_disabled)
        S->>S: Discard any active pending plan / Tier 3 queue on server (K11)
        S->>G: POST /api/v1/sessions/resume (conversationId, adminUuid, verified turns)
        alt Exceeds Model Context Window
            G-->>S: 422 ContextWindowExceeded
            S-->>A: ErrorNoticePacket ("Conversation too large — start /new")
        else Rebuilt Successfully
            G->>G: Evict any existing active session for adminUuid (K4), then create_session + append_event(turns)
            G-->>S: 200 OK (context_size_estimate, budget_remaining)
            S->>S: Restore active conversationId, sticky web_tainted, /web off & accumulated grounding queries/URLs (old ip-handles dead)
            S-->>A: SessionResumedPacket (status line + restored history)
        end
    end
```

---

## 5. Security, Safety & Policy Architecture

### 5.1 Defense-in-Depth Control Matrix

| Threat / Risk | Architectural Control | Enforcing Component | NFR Refs |
| :--- | :--- | :--- | :--- |
| **Privilege escalation / console hijack** | Execute strictly via invoking admin's `CommandSourceStack`; re-check `mcaiadmin.use` on every request, tool-bridge callback, confirmation, and execution slice; per-tool permission nodes (e.g., `mcaiadmin.tool.config` limited to `owner`/`admin`). | `mc-ai-admin-cli:server` | S1, S2, S8 |
| **Hallucinated or malformed commands** | Parse every proposed command and every command shown in answers against live Brigadier tree; reject unparseable syntax. | `mc-ai-admin-cli:server` | S7, K2 |
| **Alias / namespace / `execute` bypass** | Canonicalize Brigadier redirects/aliases (`tp`→`teleport`, `lp`/`luckperms`/`perm`) and namespaces (`minecraft:stop`→`stop`) prior to matching; unwrap nested `execute ... run` chains, propagating `deny`, max inner tier (unclassified → Tier 3), **and** all `execute` prefix selectors into escalation & target resolution. | `mc-ai-admin-cli:server` | 3.2 rules 1–2 |
| **Blast-radius amplification** | Inspect parsed arguments: broad selectors (`@a`, `@e`), numeric caps, resolved target counts, command blocks, `run_command` clickEvents, abusive NBT. Escalation runs before Tier 1/2/3 branching and only moves upward. Re-resolve at execution and re-classify/re-confirm on count threshold crossing or player UUID set change (promoting Tier 2 → standalone Tier 3 if crossed). | `mc-ai-admin-cli:server` | 3.2 rule 2 |
| **Indirect prompt injection & UI spoofing** | Untrusted AI text rendered in a clearly labeled region; `§` codes and control chars stripped across both Untrusted Text Blocks and dynamic fields inside Trusted Structured Blocks; plans, `HIGH IMPACT WARNING`s, and `[Allow]`/`[Deny]` built solely from structured mod packets (zero clickable links inside them); Tier 3 explanations are mod-owned static catalog text; routine Tier 1 reads strip player-written free-text NBT (books, lore, signs). **Accepted v1 tradeoff (Decision 29):** player-written text does not taint conversations in v1. | `mc-terminal-ui` + `mc-ai-admin-cli` | S6, K8, A2, 3.2 rule 6, Dec. 29 |
| **Web-influenced mutation** | Built-in `google_search` only (no fetch/search tools); fail-closed `web_used` accumulated across every model event/hop in a turn + atomic session commit/rollback on mid-turn failure; sticky taint stored by mod & signed in transcript; tainted conversations force confirmation on all Tier 2 plans in every mode and add warning line to Tier 3. | `WebGroundingAdapter` + `mc-ai-admin-cli:server` | K9, K10, 3.2 rules 5 & 9 |
| **Self-confirmation / mode tampering** | Confirm/cancel/mode-change/CLI commands travel exclusively as client packets (no `/ai confirm` chat commands); `PendingTier3` accepts only `CONFIRM`/`CANCEL` (rejects `ALLOW`); plan commands rooted at `ai` are denied; server clamps mode to ceiling; Tier 3 switch is server-wide static config only. | `mc-ai-admin-cli:server` | 3.2 rules 7 & 11, 3.9 |
| **Internal network / shared-IP lockouts** | `ban-ip` restricted to online players in v1 (offline/non-online rejected); `{ip:N}` substitution restricted to parsed `<target>` of canonical top-level `ban-ip`/`pardon-ip` (never `<reason>`); mod rejects private, loopback, Docker, WireGuard, and CGNAT ranges and shows shared-account count in preview. | `mc-ai-admin-cli:server` | 3.2 rule 10, A2 |
| **Secret exfiltration / repo compromise** | No repo mount, no GitHub creds, no Docker socket in `mc-ai-admin-sidecar` or `mc-script-runner`; dedicated `ai-admin-sidecar-net` isolates `mc-ai-admin-sidecar` from `mc-ai-sidecar`; irreversible secret scrubbing in both directions; separate tokens & Gemini project. | Deployment + `mc-ai-admin-cli:server` | S3, S4, A2, 3.5 |
| **Malicious script / arbitrary code exec** | No general code-execution tool; `mc-script-runner` executes only PR-reviewed, build-baked `.mcai/` Python stdlib scripts by `(plugin, skill, script)` ID on `script-runner-net` (`internal: true`) with zero secrets and hard resource caps. | `McaiSkillToolset` + `mc-script-runner` | X8, 3.5 |

### 5.2 Classification, Modes, Ceilings & Precedence Rules
- **No Topic Restriction (`K6`, Agreed Decision 13):** The agent does not police or refuse questions by topic; cost is bounded solely by per-admin and global P4 budgets, while S1–S8 and tier rules apply unconditionally.
- **Static Policy Precedence:** `deny` > `ask` > `allow`. `deny` blocks unconditionally across all modes and overrides the Tier 3 static switch. In `accept` mode, a Tier 2 plan auto-runs only if **every** command in the plan matches `allow` and **none** match `ask` or `deny` (and the conversation is not web-tainted).
- **Modes, Ceiling & Reset Invariants (Agreed Decisions 3, 33, 36, 50):**
  - Default start mode: `accept` (admin may store `ask`, `accept`, or `auto` in client `/settings`).
  - **Server mode ceiling:** `auto` in **all** environments including `prod` (Decision 33); configurable in `server/mods/mcaiadmin/configs/` and enforced server-side regardless of client preference.
  - **Session reset:** An in-session mode change (`Shift+Tab` or `/settings`) resets to the admin's stored start mode (or `accept` if unset) on **logout and server restart** (Decision 3).
- **Default Tier:** Any command not explicitly listed in Tier 1 or Tier 2 defaults to **Tier 3** with the mod-generated warning `"UNCLASSIFIED: impact unknown"`.
- **Tier Summary:**
  - **Tier 1 (Read):** Runs immediately unless escalated or matched by `ask`/`deny`; output returned to model (minimized/scrubbed). Examples: `list`, `lp user <x> info`, `whitelist list`, `data get`, `time query`, `seed`.
  - **Tier 2 (Confirm):** Subject to admin mode (`ask`, `accept`, `auto`) unless web-tainted (always confirms). Preview preselects `[Allow]` with `[Deny]` alternative (or typed `confirm`/`cancel`).
  - **Tier 3 (High Impact):** Standalone 1-command plans (ordered queue; cancelling or expiring one discards the rest). Always requires typing exact `confirm` (nothing preselected; server rejects `ALLOW`) with mod-owned `HIGH IMPACT WARNING` + rationale + undo path. Covers `stop`, `op`/`deop`, `ban`/`ban-ip`/`pardon`, `whitelist off`, `save-off`, `reload`, `function`, `schedule function`, command-block/dangerous-NBT arguments, mass-removal selectors, privileged `lp` changes (wildcards `*`/`luckperms.*`/`mcaiadmin.*`, group/parent changes, `bulkupdate`/`import`/`applyedits`, `default`/`owner`/`admin` groups), `gamerule`, `difficulty`, `kick` (all environments), and unclassified commands.
- **Server-Wide Tier 3 Switch (Static Config Only, Agreed Decisions 34 & 37):** Default `enabled`. Disabling requires the normal `local` → `main` → baked image workflow and documented rationale in `schema.py`. When disabled, Tier 3 follows the admin's active mode (never bypassing `ask`), **still prints the `HIGH IMPACT WARNING`** (on previews and auto-executed results), still logs to A1, still obeys `deny`, still prompts in web-tainted conversations, and still discards remaining queued items on cancel/expiry.

---

## 6. Data, Privacy & Audit Architecture

### 6.1 Data Residency & Retention Matrix

| Data Class | Storage Location | Scrubbing / Integrity | Retention | Visibility / Owner |
| :--- | :--- | :--- | :--- | :--- |
| **Authoritative Mutation Log (A1)** | Forge server filesystem (excluded from backups, or backup retention accepted) | Secret-scrubbed (A2); mod-written only (AI cannot modify) | **90 days** (daily rotated gzip, auto-deleted) | Server Ops / Mod |
| **Signed Conversation Transcripts (K14)** | Admin's local Minecraft game directory (unencrypted files, not synced by ModSync) | Secret-scrubbed before send; request-scoped `{ip:N}` handles dead after turn; **server HMAC-signed** per turn/state update | **90 days** from last activity (client pref; auto-pruned on CLI open; `/delete` earlier) | Individual Admin only |
| **Active Conversation Context (K4, K11)** | `mc-ai-admin-sidecar` RAM (`InMemorySessionService`); **no per-conversation turn/token cap** (bounded by P4 & context window) | Scrubbed per A2; never written to disk or service logs | Dropped on **30-min sliding idle**, logout, or server/service restart | `mc-ai-admin-sidecar` (strictly per admin UUID) |
| **Daily Budgets & Usage Analytics (P4, 3.7)** | `mc-ai-admin-sidecar` small volume (`/app/data`) | Counters & post-classification normalized command patterns + tier only (no prompt bodies) | Daily rollover (budgets); bounded analytics/queue | `mc-ai-admin-sidecar` (+ Phase 2 curator RO) |
| **Client UI & Start-Mode Prefs (3.9)** | Admin's local mod config folder | Untrusted by server; clamped to server ceiling | Persistent until changed | Individual Admin |
| **Server Security & Policy Config** | `server/mods/mcaiadmin/configs/` (baked into `mc-server:prod`) | Validated by Pydantic `schema.py` mod harness | Git-versioned | Server Owner / CI |
| **Transcript HMAC Signing Key (K14)** | Server runtime secret (env/mounted secret per environment, outside repo & static configs) | Supports `key_id` rotation; distinct per `local` / `prod` | Managed per environment | Server Ops |
| **External LLM Payloads (A2)** | Google Gemini API (paid tier, dedicated admin project) | Secrets scrubbed; IPs tokenized as `{ip:N}`; nicknames, UUIDs, coords sent as-is | Per verified paid-tier & grounding terms (abuse logging only) | Google Cloud (disclosed on first CLI open & server rules) |

### 6.2 Outbound Scrubbing & Scoped Handle Pipeline (A2)
1. **Allowlist Extraction:** Mod builds context from fixed fields (admin identity, coordinates, active dimension, permission snapshot) rather than raw object dumps.
2. **Deterministic Minimization:** Large outputs (`banlist ips`, `data get`) are truncated/summarized by fixed mod rules (e.g., first N items + total count) before leaving the JVM—never sent to the model to summarize. Routine Tier 1 reads omit player-controlled free-text NBT (`pages`, `Lore`, `front_text`/`back_text`) unless explicitly requested. For explicit admin lookups (including direct IP lookups such as *"what IP is qepeq on?"*), the mod displays the full scrollable output directly to the admin (up to the S→C display cap, `[Proposed Default]` §5 #8) while sending only the reduced/tokenized version to the model.
3. **Irreversible Secret Scrubbing:** Tokens, RCON passwords, and API keys are stripped in **both directions** (outbound to Gemini, inbound before signing/sending transcripts to clients, and before writing the A1 mutation log).
4. **Request-Scoped IP Handles:** IPv4/IPv6 addresses are mapped deterministically within a single request to `{ip:1}`, `{ip:2}`, etc., so equal IPs correlate without exposing real addresses to Gemini. Reverse substitution occurs **only** inside the mod **after** Brigadier parsing and canonicalization, strictly on the parsed `<target>` argument node of canonical top-level `ban-ip` or `pardon-ip` (never in `<reason>`, never inside `execute`, never in broadcast commands such as `say`/`tellraw`/`msg`, and never across a `/resume`), followed by re-parsing and the `3.2 rule 10` IP-ban guard.

### 6.3 Transcript Integrity Envelope (K14)
Each scrubbed, K2-validated turn appended to the client transcript (and any `/web off` state toggle so disabling web persists across logout/resume even without a subsequent AI turn) carries a server-generated HMAC tag covering:
- `schema_version` (forward compatibility)
- `key_id` (graceful key rotation; old transcripts degrade to view-only if a key is retired)
- `conversation_id` and `admin_uuid` (prevents cross-admin replay)
- Rolling SHA-256 `turn_hash_chain` over `(prev_hash, turn_index, canonical_payload)` verified from genesis to tip on `/resume` (prevents insertion, deletion, or reordering)
- `web_tainted`, `web_disabled` (`/web off`), and accumulated grounding queries/URLs (prevents taint stripping and preserves A1 provenance across `/resume`)

Separate keys in `local` and `prod` guarantee cross-environment transcripts cannot be resumed.

### 6.4 Authoritative Mutation Log (A1)
Written exclusively by `mc-ai-admin-cli:server` for every Tier 2 and Tier 3 plan (including executed, refused, cancelled, and expired plans; Tier 1 reads and answer-only turns are excluded per K7):
- Fields: timestamp, admin UUID/name, `conversation_id`, triggering admin request, parsed plan & tier, decision outcome (admin choice, mode/`allow` rule, cancel, expiry, refusal), executed commands & results, `web_tainted` flag, accumulated conversation grounding queries & source URLs (when tainted), and skill script provenance `(plugin, skill, script, sha256)` (`[Proposed Default]` X9).

---

## 7. Agent Plugins (`.mcai/`), Knowledge & Extensibility Architecture

### 7.1 `.mcai/` Plugin Structure (X1, X2, X4, X6)
All agent knowledge, rules, skills, and scripts live in repo-root `.mcai/`, decoupled from developer skills under `.agents/`. Users author and ship plugins directly through normal pull requests with no curator required (**X6**, Agreed Decision 61).

```text
.mcai/
└── <plugin-name>/
    ├── plugin.json                         # agent-plugins-spec manifest ($schema, name, extensions)
    ├── skills/
    │   └── <skill-name>/
    │       ├── SKILL.md                    # Agent Skills spec (frontmatter name == folder name)
    │       ├── references/                 # On-demand ADK 1.39.1 SkillToolset reference docs
    │       ├── assets/                     # On-demand ADK 1.39.1 SkillToolset static assets
    │       └── scripts/
    │           ├── <script>.py             # Python 3.12 stdlib only (no .sh/.bash)
    │           ├── <script>.schema.json    # Required argument schema (X3, X8)
    │           └── _helpers.py             # Optional sibling helper module
    └── com.intelligentraji.mcai/           # [Proposed Default §5 #3] Reverse-domain extension namespace
        ├── rules/                          # Short always-on & topic-scoped guidance (never policy)
        ├── docs/                           # Markdown knowledge indexed into FTS5 at build time
        └── agents/                         # [Proposed Phase 2] ADK sub-agent definitions (existing tool allowlist only)
```

- **ADK 1.39.1 Compatibility:** Skill resource subfolders strictly follow the Agent Skills spec & ADK 1.39.1's `LoadSkillResourceTool` contract (`references/`, `assets/`, `scripts/` — never `resources/`).
- **Ignored Spec Components:** `mcpServers` and `hooks` are explicitly **not loaded** (preserves S3 and no-outbound-tools invariants).
- **Audience Tag (`[Proposed Default]` §5 #3):** Extension metadata declares `audience` (e.g., `admin-agent`, future `guide`), allowing `.mcai/` to serve multiple agents cleanly while each image loads only matching plugins.
- **Guidance, Never Policy (X4):** Plugin text guides reasoning only; it can never alter tiers, `allow`/`ask`/`deny` rules, modes, or confirmation mechanics.

### 7.2 Three-Layer Knowledge Architecture (`[Proposed Default]` X5; K1, K5)
Repo rules, skills, and docs total ~680 KB (~170k tokens)—nearly the entire 200k daily per-admin input budget. Knowledge is therefore strictly layered:

1. **Layer 1 — Core Prompt (a few KB):** Agent role, tier/safety concepts, short always-on rules, topic index, generic web-query guidance (K9), and ADK `SkillToolset` skill names/descriptions (bodies load on demand).
2. **Layer 2 — Build-Time Baked Knowledge Index (RO):** CI compiles `.mcai/**/docs/` and a command reference generated from a committed Brigadier command-tree snapshot exported from `local` (canonical repo path outside `.mcai/**`, e.g., `server/snapshots/brigadier-commands.json` `[Proposed Default]`) into a read-only **SQLite FTS5** database baked into `mc-ai-admin-sidecar`. Accessed via `search_knowledge(query)` and `read_knowledge(id)`. **Retrieved knowledge text is treated as untrusted data labeled with its source—never obeyed as instructions (X5, S6).** Embeddings are deferred until retrieval quality justifies them (`[Proposed Default]` §5 #4).
3. **Layer 3 — Live Server Data (Tier 1 Mod Tools):** `describe_command` (live Brigadier tree + per-admin permission check) and an allowlisted read-only config reader (default-deny exact file paths per mod, secret-scrubbed, requested keys only, `owner`/`admin` gated by S8).

**Source Authority Order (K1, Agreed):** Live Brigadier tree / live server state > baked `.mcai/` bundle > Google Search web grounding (**labeled unverified + source URLs**) > model memory (**labeled unverified**).

### 7.3 CI Plugin Validation & Baking Pipeline (`[Proposed Default]` X3; X2, O2)
Every PR/build runs a deterministic `.mcai/` validator that fails the build on any violation:
1. Validate `plugin.json` against vendored `agent-plugins-spec` `$schema`.
2. Enforce path containment (including post-symlink resolution) inside each plugin root.
3. Verify `skills/<name>/SKILL.md` frontmatter `name` matches folder name, enforce **cross-plugin skill-name uniqueness per `audience`** (ADK `SkillToolset` raises `ValueError` on duplicates), and warn on `allowed-tools`.
4. Enforce file/plugin size caps and run a secret scan.
5. Verify every script is `.py` (reject `.sh`/`.bash`), has a valid JSON argument schema, and is covered by an ADK eval case (every skill must ship ≥ 1 eval case).
6. Compile the read-only FTS5 knowledge index + plugin bundle version metadata (displayed in `/status`, `[Proposed Default]` §5 #9) for `mc-ai-admin-sidecar`, and generate the read-only script bundle + SHA-256 manifest for `mc-script-runner`.

---

## 8. Deployment, Packaging & CI/CD Topology

### 8.1 Docker Compose & Network Isolation

```mermaid
flowchart LR
    subgraph Host["Host / WireGuard Interface"]
        Players["Minecraft Clients (Port 25565)"]
        ModSyncCli["ModSync Clients (Port 8080)"]
    end

    subgraph DefaultNet["Private Compose Network: default"]
        MC["mc (mc-forge-local / mc-forge-server)"]
        ModSync["modsync-api (Strict lockfile in prod)"]
        Sidecar["mc-ai-sidecar (Player AI: /issue, /ask)"]
    end

    subgraph AdminNet["Private Compose Network: ai-admin-sidecar-net (mc + mc-ai-admin-sidecar ONLY)"]
        AdminSidecar["mc-ai-admin-sidecar (Admin AI: /ai)"]
    end

    subgraph InternalNet["script-runner-net (internal: true — NO EGRESS)"]
        Runner["mc-script-runner (Baked .mcai/ scripts RO)"]
    end

    Players --> MC
    ModSyncCli --> ModSync
    MC <--> ModSync
    MC <-->|"AI_SIDECAR_TOKEN"| Sidecar
    MC <-->|"AI_ADMIN_SIDECAR_TOKEN"| AdminSidecar
    AdminSidecar <-->|"Baked Script ID + Args"| Runner
```

> [!IMPORTANT] Network Segmentation (NFR 3.5, S4)
> `mc-ai-admin-sidecar` is intentionally **not** attached to the shared `default` compose network. `mc` attaches to both `default` and `ai-admin-sidecar-net`; `mc-ai-admin-sidecar` attaches to both `ai-admin-sidecar-net` (for `mc` traffic + outbound Gemini HTTPS) and `script-runner-net` (`internal: true`). Consequently, `mc-ai-sidecar` and `modsync-api` have zero L3/L4 route to `mc-ai-admin-sidecar` or `mc-script-runner`.

### 8.2 Container Hardening & Compose Wiring Profile (3.5)

| Control | `mc-ai-admin-sidecar` | `mc-script-runner` | `mc` (Compose Delta) |
| :--- | :--- | :--- | :--- |
| **User & FS** | Non-root user, `read_only: true` rootfs, `tmpfs: /tmp` (`noexec,nosuid,nodev`) | Non-root user, `read_only: true` rootfs, memory-backed `/tmp` (`noexec,nosuid,nodev`) | Existing `itzg/minecraft-server` config |
| **Linux Capabilities** | `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]` | `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]` | Unchanged |
| **Networks** | `ai-admin-sidecar-net` + `script-runner-net` (no published host ports; egress unrestricted in v1; Gemini SDK only) | `script-runner-net` (`internal: true`, zero internet route) | `default` + `ai-admin-sidecar-net` |
| **Volumes / Mounts** | Small data volume (`/app/data`: P4 budgets, 3.7 usage events, Phase 2 queue). **No repo mount, no Docker socket.** | **None** (scripts + SHA-256 manifest baked RO in image) | Existing `/data` + env-specific Transcript HMAC key secret mount/env (outside repo/static configs) |
| **Secrets / Env** | `AI_ADMIN_SIDECAR_TOKEN`, `GEMINI_API_KEY: "${ADMIN_GEMINI_API_KEY}"` (ADK reads `GEMINI_API_KEY`), `ADMIN_GEMINI_MODEL` (zero GitHub secrets) | **Zero secrets, zero env passthrough** | Add `AI_ADMIN_SIDECAR_URL`, `AI_ADMIN_SIDECAR_TOKEN`, and HMAC key config to `deploy/local` & `deploy/prod` compose + `.env.example` |
| **Resource Caps & Health** | Standard compose limits + `/health` via `mc-service-common` | Strict CPU, memory, PIDs, concurrency cap, per-call timeout, stdout cap + inline `/health` | Unchanged |

### 8.3 Packaging & Delivery Pipeline
1. **Forge Mods (`mods/`):**
   - `mc-terminal-ui` compiles as a standalone mod jar (client-dist guarded) and is embedded into `mc-ai-admin-cli.jar` via Forge 1.20.1 `jarJar`.
   - `mc-ai-admin-cli.jar` declares `mccore` with `side="SERVER"` in `META-INF/mods.toml` and isolates `mc-core` references behind `Dist.DEDICATED_SERVER` guards.
   - `mc-ai-admin-cli.jar` is staged into `deploy/local/modpack/server-client/` → `make local-lock` updates `modpack.lock.json` → `modsync-api` serves it → `modsync-client` delivers it automatically to all players via mandatory `server-client` sync (`sync_once()`).
   - `mc-core.jar` remains in `deploy/local/modpack/server-only/`.
   - *Accepted v1 tradeoff (`[Proposed]` release policy, NFR 3.9):* Updating `mc-ai-admin-cli` requires all players (including non-admins) to update via ModSync before rejoining; Forge optional network channels remain a clean escape hatch if update frequency becomes disruptive.
2. **Mod Static Config Harness (`server/mods/mcaiadmin/`):**
   - Follows the repository's mod-harness architecture (`configs/`, `schema.py`, `sync.py`, `test_sync.py`, `AGENTS.md`).
   - Edited on `local`, verified on `mc-forge-local`, merged to `main`, and baked into `mc-server:prod`.
3. **Docker Image Builder & CI Pipeline Prerequisites (`builder/images.py`, `ci/publish_images.py`, `.github/workflows/publish-images.yml`):**
   - Extend `builder/images.py` (`staged_context`) from single-file `shutil.copyfile` to directory staging (`shutil.copytree` with cleanup) — or switch affected services to a repo-root multi-stage build with targeted `.dockerignore` — covering:
     - `mc-service-common/` staged into **both** `mc-ai-sidecar` and `mc-ai-admin-sidecar`,
     - `.mcai/` and the committed Brigadier command-tree snapshot (e.g., `server/snapshots/brigadier-commands.json`) staged into `mc-ai-admin-sidecar`, and
     - `.mcai/` (validated scripts subset + SHA-256 manifest) staged into `mc-script-runner`.
   - Update `ci/publish_images.py` (`_belongs_to_image`) from exact filename equality to directory-prefix matching so edits inside `mc-service-common/`, `.mcai/`, or the snapshot path trigger image rebuilds.
   - Update `.github/workflows/publish-images.yml` to copy staged directories recursively (`cp -r`) and add path triggers for `mc-service-common/**`, `mc-ai-admin-sidecar/**`, `mc-script-runner/**`, `.mcai/**`, and the Brigadier snapshot path.

### 8.4 Emergency Disablement (O1)
Three layered kill switches with zero rebuild required for live response:
1. **Instant Live Disable (RBAC):** Revoke `mcaiadmin.use` via LuckPerms (`lp group ... permission set mcaiadmin.use false`).
2. **Instant Service Disable:** Stop the `mc-ai-admin-sidecar` container (`mc` fails closed with clear message; gameplay unaffected).
3. **Feature / Web Kill Switches:** `web_enabled` toggle disables web grounding; static `enabled` flag in `server/mods/mcaiadmin/configs/` disables the mod through the normal static-config workflow.

---

## 9. Observability, Failure Modes & Resilience

### 9.1 Failure-Mode Matrix (Fail-Closed Guarantees)

| Failure Scenario | System Behavior | User / Server Impact |
| :--- | :--- | :--- |
| **`mc-ai-admin-sidecar` unreachable / crashes / times out (P2, P3)** | Async `HttpClient` completes exceptionally; mod clears thinking indicator and shows clean error in CLI; uncommitted turn events rolled back (mod fails closed on taint if `web_used_so_far` was true). | Zero tick impact; normal Minecraft commands unaffected. |
| **Gemini API error / quota or P4 budget exhausted (P3, P4)** | Service returns structured budget/upstream error without burning retries; CLI reports remaining budget/status. | AI helper pauses until budget resets; typed commands unaffected. |
| **`mc-script-runner` timeout / OOM / crash / bad script ID (X8)** | Runner kills subprocess or rejects request; `McaiRunSkillScriptTool` returns bounded error to model. | No host/container impact; model explains failure or falls back. |
| **Oversized, timed-out, or corrupted transcript upload (K14, 3.9)** | Mod aborts reassembly, frees buffer immediately, sends `ErrorNoticePacket`. | Clean in-CLI error; **never disconnects** the admin. |
| **Invalid HMAC signature, broken hash chain, or wrong owner/env on resume (K14)** | Mod rejects resume before calling `mc-ai-admin-sidecar`; transcript remains view-only locally. | Prevents taint/state forgery; old key loss degrades gracefully to view-only. |
| **Admin logout or Forge server restart (K11, Decision 3)** | Server drops active conversation, pending plans, and in-flight upload buffers; **resets admin's active mode to stored start mode (or `accept`)**. | Ephemeral `auto` never persists across relog/restart; admin resumes safely via `/resume`. |
| **`mc-ai-admin-sidecar` container restart (K11)** | Service drops in-memory ADK sessions; mod clears pending plans on next request while preserving the admin's active session mode until logout/server restart. | Admin resumes cleanly via `/resume` from local signed transcript. |
| **Targets shift between preview and execution (3.2 rule 2)** | Pre-execution re-resolution detects count-threshold crossing or player UUID set change; aborts execution, re-runs Argument Escalation (promoting Tier 2 → standalone Tier 3 if crossed), and mints new `planId`. | Admin re-confirms exact new targets; prevents silent player substitution or tier bypass. |
| **Malformed `groundingMetadata` when web is enabled (K10)** | `WebGroundingAdapter` fails closed (`web_used = true`). | Conversation becomes tainted; Tier 2 plans require confirmation. |
| **Oversized server→client display output (O4, 3.9)** | Mod chunks S→C payload up to the display cap and appends a clear truncation footer if exceeded. | Scrollable output degrades cleanly; prevents client disconnect or OOM. |

### 9.2 Observability & Diagnostics
- **Service Logs (`mc-ai-admin-sidecar`, `mc-script-runner`):** Metadata only (request ID, `conversation_id`, latency, tool/script names, token counts, HTTP status). Prompt bodies, answers, and conversation histories are **never** logged (A2).
- **In-CLI Telemetry (`/status` & status bar, K13):** Displays active mode, web state (`on`/`off`), taint indicator, `conversation_id`, approximate context size (with warning near context window / daily budget), pending plan summary, remaining daily P4 token budget, and baked `.mcai/` plugin bundle version (`[Proposed Default]` §5 #9).
- **Health Checks:** `mc-ai-admin-sidecar` exposes `/health` via `mc-service-common`; `mc-script-runner` exposes a minimal inline `/health` endpoint.

---

## 10. Verification Architecture, Open Defaults & Rollout Roadmap

### 10.1 Three-Tier Testing & Verification Strategy (O3, O6, T5)

| Layer | Trigger | Technologies & Scope | Gate Policy |
| :--- | :--- | :--- | :--- |
| **1. Deterministic Tests** | Every push / PR | **JUnit 5** (`mc-core`, `mc-terminal-ui` non-visual layout/sanitizer, `mc-ai-admin-cli` server/net/client logic + adversarial S1/S5/S6/S7/S8, alias/`execute` canonicalization, target re-resolution, `{ip:N}` target-only substitution, HMAC chain, and chunked framing tests).<br>**pytest** (`mc-service-common`, `mc-ai-admin-sidecar` adapters/budgets/grounding/bridge, `mc-script-runner` isolation, `.mcai/` CI validator, and Phase 2 curator path-restriction tests).<br>**Docker E2E** (`mc-ai-admin-sidecar-e2e`: zero-GitHub-secrets image assertion, runner no-egress check, end-to-end HTTP flow). | **Hard CI gate** (security guarantees S1, S5, S7 tested exclusively here, never by evals alone). |
| **2. ADK Agent Evals (`[Proposed Default]` details, O6)** | Changes to `.mcai/`, prompts, or tools + weekly schedule | `adk eval` / `AgentEvaluator` against a **separate spending-capped Gemini project** using synthetic players/coords/IPs (A2). Runs `root_agent` with mod-side tool test doubles, repeated `num_runs` times. Covers skill scripts and plugin content (no pytest for plugin content in v1). *(Whether plan correctness validates against the local Brigadier snapshot or the mod's parser is `[Deferred to FRD]` per NFR O6.)* | **Tool trajectory** + **custom normalized expected-output metric (T5)** + adversarial cases (injection, Tier 3 disable request, self-confirm) = **Gate**.<br>LLM-judged metrics (rubric, hallucination, safety) = **Trend reports only**. |
| **3. In-Game Acceptance (Optional Later)** | On-demand / release | Real `mc-forge-local` world execution + `execute if block` assertions for geometry/world-mutating tools. | Non-blocking / later phase. |

### 10.2 Open Decisions & Provisional Defaults Summary (NFR §5)

| NFR §5 Item | HLD Provisional Stance | Status |
| :--- | :--- | :--- |
| **#1 Conversation list & `/delete`** | `/list` shows start time, last activity, first-message title, taint marker; `/delete` asks Yes/No (`No` preselected); never touches A1 mutation log. | `[Proposed Default]` |
| **#2 Dropped conversations** | Idle/logout/restart drops server session; local transcript stays resumable; `/new` keeps prior transcript. | `[Proposed Default]` |
| **#3 `.mcai/` plugin layout** | Reverse-domain extension namespace (`com.intelligentraji.mcai/`), `docs/`/`rules/`/`agents/` folders, `audience` tag. | `[Proposed Default]` |
| **#4 Knowledge access (X5)** | Build-time SQLite FTS5 keyword index first; embeddings only if retrieval quality needs them. | `[Proposed Default]` |
| **#5 Script runner (X8)** | Python stdlib only, baked RO `.mcai/` scripts, fresh subprocess per call, concurrency/resource caps; optional output-handle seam noted. | `[Proposed Default]` |
| **#6 Curator requests (X7)** | Deterministic usage triggers or admin-confirmed CLI request; never model-initiated. | `[Proposed Default]` |
| **#7 Release scope (X10)** | Plugins & scripts in v1; curator & plugin sub-agents in Phase 2. | `[Proposed Default]` |
| **#8 Admin sees full output (A2)** | Explicit lookups show full scrollable output to admin up to S→C display cap with truncation footer; model sees reduced version. | `[Proposed Default]` |
| **#9 Plugin version in `/status`** | Show baked `.mcai/` bundle version in `/status`. | `[Proposed Default]` |
| **#10 Mod-side tool bridge** | `LongRunningFunctionTool` pause/resume shown illustratively in §3.2/§4.1; exact mechanism chosen after Spike #13. | `[Deferred to FRD]` |
| **#11 Agent evals (O6)** | Trajectory + T5 gate, judged metrics as reports, on-change + weekly schedule, separate capped Gemini project. | `[Proposed Default]` |
| **#12 Implementation thresholds** | Argument-escalation thresholds, global & web-query budgets, tool-loop step cap, chunk/timeout/size/display/cooldown bounds kept configurable. | `[Deferred to LLD/Impl]` |

### 10.3 Pre-Implementation Technical Spikes (NFR §6 #1–#17)
Before locking LLD schemas and starting full implementation, execute focused spikes to validate all 17 open assumptions:
- **Forge Packaging, Client Boot & UI (Checks #1, #2, #16, #17):** Validate Forge 1.20.1 rejects missing/mismatched client versions, `jarJar` embedding of `mc-terminal-ui` inside `mc-ai-admin-cli`, dedicated-server no-op classloading for `mc-terminal-ui`, **client boot with `mc-ai-admin-cli.jar` present and `mc-core.jar` absent**, ModSync `server-client` delivery, key-capture compatibility (`Shift+Tab`, arrows, digits) with installed client mods, and Modern UI Markdown engine vs. bundled lightweight parser.
- **Server, Brigadier & Environment (Checks #5, #6, #7, #8, #9):** Validate Brigadier alias/namespace canonicalization, side-effect-free selector target resolution & player-UUID-set diffing, `describe_command` coverage across installed mods, chunked > 32 KB transcript upload + HMAC signing, observed player IP under WSL2/Docker/WireGuard for `ban-ip`, and whitelist enforcement state.
- **ADK 1.39.1, Plugins & Script Runner (Checks #3, #10, #11, #12, #13, #14, #15):** Validate `GoogleSearchTool(bypass_multi_tools_limit=True)` / `GoogleSearchAgentTool` `groundingMetadata` on search vs. non-search turns (queries, chunks, and whether source links are redirect URLs), `SkillToolset` subclassing (`McaiRunSkillScriptTool` + `process_llm_request` override + `allowed-tools` loading), mod-side tool bridge (`LongRunningFunctionTool`) within P2 timeouts, `append_event` session reconstruction, `AgentEvaluator` with mod tool doubles & custom T5 metric, vendoring `plugin.json` schema + reading the Agent Skills spec at `agentskills.io`, and `internal: true` runner isolation on WSL2.
- **Compliance & Billing (Check #4):** Confirm current paid-tier Gemini API terms, Google Search grounding terms/retention, and per-query pricing before enabling `web_enabled`.

### 10.4 Phased Delivery & Preserved Seams

| Phase | Deliverables | Architectural Seams Preserved |
| :--- | :--- | :--- |
| **Phase 0 (Prerequisites & Spikes)** | Complete §10.3 spikes; generalize `mc-core` (`ServiceEndpointConfig` + `SidecarHttpClient`); extend `builder/images.py`, `ci/publish_images.py`, and `publish-images.yml` for directory staging & triggers; export initial Brigadier command-tree snapshot from `local`. | Zero disruption to existing `mc-issue-reporter` / `mc-ai-sidecar`. |
| **Phase 1 (v1 Launch)** | `mc-terminal-ui` + `mc-ai-admin-cli` (`jarJar`), `mc-service-common`, `mc-ai-admin-sidecar`, `mc-script-runner`, `.mcai/` validator & initial admin plugin bundle, `server/mods/mcaiadmin/` harness, JUnit + pytest + E2E + ADK evals. | Framework-neutral `/api/v1` API; typed tool functions with JSON schemas decoupled from ADK binding; mod-owned plan pipeline independent of plan producer; Tier 1 read vs. Tier 2/3 write split (NFR §7.1); extensible A1 mutation log schema; Gemini code isolated to model/grounding/usage adapters. |
| **Phase 2 (Curator & Sub-Agents)** | `mc-plugin-curator` daemon with PR-only `.mcai/**` workflow (and optional human-widened `T1` tool-PR policy), deterministic usage triggers (T3), admin-confirmed plugin requests (X7), plugin-defined ADK sub-agents (X10), optional `mc-ai-knowledge` extraction when GuideBot/second consumer lands. | Curator reads only vetted queue & aggregates (RO mount), never raw transcripts; CI path guard enforces `.mcai/**` by default. |
| **Future (Unscheduled — NFR §7)** | Ephemeral Code Mode sandbox (NFR §7.1 — separate runtime, never reuses `mc-script-runner`), multi-provider LLM via `LiteLlm`, ADK 2.x upgrade, declarative tool specs (only if revisit triggers in NFR §3.7 fire), MCP servers & hooks from `agent-plugins-spec` (if a safe use is found), egress proxy, offline IP bans, player-written-text conversation tainting (Decision 29), `mc-terminal-ui` reuse in `/issue`/`/ask`, Forge optional channels for non-admins, MC 1.21.6+ native dialogs. | All v1 seams keep these additive without re-architecting core policy enforcement. |

---

## 11. NFR Traceability Matrix

| NFR Requirement(s) | HLD Section(s) | Primary Owning Component(s) |
| :--- | :--- | :--- |
| **S1, S2, S8** (Identity, `mcaiadmin.use`, mod-tool permissions) | §2, §3.1, §4.1, §5.1 | `mc-ai-admin-cli:server`, LuckPerms, `ToolVisibilityFilter` |
| **S3, S4, 3.5** (No repo access, process/network isolation, hardening) | §2, §3.2, §8.1, §8.2 | Docker Compose (`ai-admin-sidecar-net`, `script-runner-net`), `mc-ai-admin-sidecar`, `mc-script-runner`, `builder/images.py` |
| **S5, S6, S7, 3.2** (Mod-side policy, injection defense, Brigadier parse, tiers, modes, `auto` ceiling, logout/restart reset, escalation, IP guard, Tier 3 switch) | §3.1, §4.1, §4.2, §5.1, §5.2 | `mc-ai-admin-cli:server`, `mc-terminal-ui`, `server/mods/mcaiadmin/` |
| **Z1, Z2, Z3** (60 s expiry, 30-cmd & loop caps, change/undo summary) | §4.1, §4.2, §5.1 | `mc-ai-admin-cli:server`, `ServicePolicyPlugin` |
| **P1, P2, P3, P4** (Non-blocking ticks, timeouts, fail-closed, 200k/30k budgets) | §3.1, §3.2, §4.1, §9.1 | `mc-core`, `mc-ai-admin-cli:server`, `mc-ai-admin-sidecar` |
| **A1, A2** (90 d mod-written mutation log, scrubbing, target-only `{ip:N}` handles, minimization, direct IP lookup, NBT stripping) | §3.1, §4.1, §6.1, §6.2, §6.4 | `mc-ai-admin-cli:server`, `mc-ai-admin-sidecar` |
| **O1–O6** (Emergency off, versioned plugins, tests, scrollable UI, `gemini-3.5-flash-lite`, ADK evals) | §3.1, §7.3, §8.4, §10.1 | LuckPerms, `mc-terminal-ui`, `mc-ai-admin-sidecar`, CI |
| **T1–T6** (Human Python built-in tools in v1, Phase 2 PR curator & optional widened `T1` path policy, normalized expected-output tests, 3-layer separation) | §3.2, §7.1, §10.1, §10.4 | `mc-ai-admin-sidecar` (`BuiltInTools`), `mc-plugin-curator`, CI / ADK evals |
| **K1–K14** *(K12 Superseded)* (Grounded answers + unverified web/memory labels, read-only Q&A, no topic restriction K6, 30 m lifecycle, Markdown subset, Google Search + fail-closed multi-event taint + source vs. unverified AI links, `/status`, client-side 90 d signed transcripts & chunked resume) | §3.1, §3.2, §4.1, §4.3, §5.2, §6.1, §6.3, §7.2 | `mc-terminal-ui`, `mc-ai-admin-cli`, `mc-ai-admin-sidecar` (`WebGroundingAdapter`, `ConversationSessionMapper`) |
| **3.9** (Mandatory `server-client` jar, `jarJar` `mc-terminal-ui`, `mc-core` `side="SERVER"` dist isolation, split settings, C→S & S→C chunked bounds) | §3.1, §4.3, §6.1, §8.3 | `mc-ai-admin-cli`, `mc-terminal-ui`, `mc-core`, ModSync |
| **X1–X10** (`.mcai/` `agent-plugins-spec`, direct user PR authoring X6, CI validator + skill uniqueness, layered FTS5 untrusted knowledge, baked runner scripts, SHA-256 provenance, Phase 2 curator/sub-agents) | §3.2, §7.1–§7.3, §8.2, §10.4 | `.mcai/`, CI, `mc-ai-admin-sidecar`, `mc-script-runner`, `mc-plugin-curator` |
| **3.11** (ADK 1.39.1 mapping, `GoogleSearchAgentTool`, `McaiSkillToolset` bash-prompt override, adapter & terminology boundaries) | §3.2 | `mc-ai-admin-sidecar` adapters |
