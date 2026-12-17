# Milestone 0 Spike Findings: In-Game AI Admin Helper (`/ai`)

> **Tracks:** NFR Section 6 Verification Checklist (Checks 1–17 + HLD Client Boot Check) & Milestone 0 Spikes ([Sub-Epic #68](https://github.com/intelligentRaji/minecraft-server/issues/68))  
> **Companion Documents:**
> - [minecraft_ai_admin_helper_nfr.md](./minecraft_ai_admin_helper_nfr.md)
> - [minecraft_ai_admin_helper_hld.md](./minecraft_ai_admin_helper_hld.md)
> - [minecraft_ai_admin_helper_plan.md](./minecraft_ai_admin_helper_plan.md)

---

## Status Summary (All 17 NFR Section 6 Checks + HLD Client Boot Check)

| Spike | NFR §6 Checks | Status | Key Outcome / Decision |
| :--- | :--- | :---: | :--- |
| **Spike 1** ([#70](https://github.com/intelligentRaji/minecraft-server/issues/70)) | Checks 4, 10, 16 | **PASS** | Paid billing = no training; 100/day global & 40/day per-admin web-query caps; Search Suggestions HTML caveat noted; `plugin.schema.json` verified & vendor-ready; **reject Modern UI → build custom lightweight Markdown parser in `mc-terminal-ui`**. |
| **Spike 2** ([#71](https://github.com/intelligentRaji/minecraft-server/issues/71)) | Checks 3, 11, 13, 14, 15 | **PASS** | All 5 ADK `1.39.1` checks passed (offline + live `gemini-3.5-flash-lite`): `SkillToolset` subclass works; `LongRunningFunctionTool` must return `None`; `append_event` works after `delete_session()`; `web_search_queries` exposed; source URLs are `grounding-api-redirect`; `google-adk[eval]` in optional `[eval]` extra; eval cost ~$0.16/full run. |
| **Spike 3** ([#72](https://github.com/intelligentRaji/minecraft-server/issues/72)) | Check 12 | **PASS** | 14/14 WSL2 Docker isolation checks passed: `internal: true` air-gap blocks DNS/TCP/HTTPS; RO rootfs + `tmpfs /tmp` (`noexec`) + `cap_drop: ALL` + `NoNewPrivs=1` + `uid=10001` + `pids_limit: 64` + 2 s timeout + 4096 B stdout cap + concurrency semaphore. Always set `PYTHONDONTWRITEBYTECODE=1` and `init: true`. |
| **Spike 4** ([#73](https://github.com/intelligentRaji/minecraft-server/issues/73)) | Checks 5, 6 | **PASS (Action)** | **Critical catch:** Minecraft sees only the shared gateway IP on both `local` (`172.19.0.1`/`172.20.0.1`) and `prod` (`10.100.0.1`, 32/32 joins across 4 players). **Deny `/ban-ip` (and Paradigm IP-ban aliases) by default in v1.** Whitelist is disabled (`false`, 0 entries) on both environments. |
| **Spike 5** ([#74](https://github.com/intelligentRaji/minecraft-server/issues/74)) | Checks 7, 9 | **PASS** | 48/48 live Brigadier pytest cases passed on `mc-forge-local` (210 roots, 39 greedy-string roots, 5 true redirects). Combine Brigadier redirects + `minecraft:` stripping + static alias map; inspect `EntitySelector` + `GameProfileArgument` + `ScoreHolderArgument`; escalate greedy-string selectors to Tier 3; deny `sudo`/`restart` and Tier 3 `ccl killall`; keep policy server-owned. |
| **Spike 6** ([#75](https://github.com/intelligentRaji/minecraft-server/issues/75)) | Checks 1, 2, 8, 17 + Client Boot | **PASS** | 7/7 JUnit 5 + live server + live Windows client passed: **`transitive = false` required on `jarJar(project(':mc-terminal-ui'))`** (53 KB vs 88 MB); dedicated-server no-op; client boots with `mc-core.jar` absent (`side="SERVER"`); ModSync delivery & missing-mod rejection work; key capture clean; `90,812 B` raw (`29,373 B` gzip, 2 chunks `<= 24 KB`, 162 turns, `~10,019` est. tokens) verified with zero disconnects on all error paths. |

### Per-Check Coverage Matrix (NFR Section 6)

| Check | Topic | Spike | Result |
| :---: | :--- | :---: | :---: |
| **1** | Required client mod rejection & ModSync `server-client` delivery | Spike 6 ([#75](https://github.com/intelligentRaji/minecraft-server/issues/75)) | **PASS** |
| **2** | CLI keyboard handling (`Shift+Tab`, arrows, `Enter`, digits `1`–`5`) | Spike 6 ([#75](https://github.com/intelligentRaji/minecraft-server/issues/75)) | **PASS** |
| **3** | ADK 1.39.1 `groundingMetadata` shape (non-search vs. search turn) | Spike 2 ([#71](https://github.com/intelligentRaji/minecraft-server/issues/71)) | **PASS** |
| **4** | Gemini paid-tier terms & Google Search grounding pricing | Spike 1 ([#70](https://github.com/intelligentRaji/minecraft-server/issues/70)) | **PASS** |
| **5** | Observed player IP under WSL2/Docker & WireGuard (`/ban-ip`) | Spike 4 ([#73](https://github.com/intelligentRaji/minecraft-server/issues/73)) | **PASS (Deny `/ban-ip` in v1)** |
| **6** | Whitelist enabled & enforcement state (`local` & `prod`) | Spike 4 ([#73](https://github.com/intelligentRaji/minecraft-server/issues/73)) | **PASS (Disabled on both)** |
| **7** | Live Brigadier `describe_command` coverage & per-source perms | Spike 5 ([#74](https://github.com/intelligentRaji/minecraft-server/issues/74)) | **PASS** |
| **8** | HMAC transcript signing, >32 KB chunked upload, error handling & token size | Spike 6 ([#75](https://github.com/intelligentRaji/minecraft-server/issues/75)) | **PASS** |
| **9** | Brigadier canonicalization, read-only selector resolution & `/execute` chains | Spike 5 ([#74](https://github.com/intelligentRaji/minecraft-server/issues/74)) | **PASS** |
| **10** | `agent-plugins-spec` `plugin.schema.json` & `agentskills.io` spec | Spike 1 ([#70](https://github.com/intelligentRaji/minecraft-server/issues/70)) | **PASS** |
| **11** | ADK 1.39.1 `SkillToolset` subclassing, `allowed-tools` & ADK 2.x notes | Spike 2 ([#71](https://github.com/intelligentRaji/minecraft-server/issues/71)) | **PASS** |
| **12** | `mc-script-runner` Docker air-gap isolation & resource caps on WSL2 | Spike 3 ([#72](https://github.com/intelligentRaji/minecraft-server/issues/72)) | **PASS** |
| **13** | Mod-side tool bridge (`LongRunningFunctionTool` pause/resume) | Spike 2 ([#71](https://github.com/intelligentRaji/minecraft-server/issues/71)) | **PASS** |
| **14** | ADK `InMemorySessionService.append_event` resume & `web_search_queries` | Spike 2 ([#71](https://github.com/intelligentRaji/minecraft-server/issues/71)) | **PASS** |
| **15** | ADK `AgentEvaluator` custom metrics, packaging & eval cost estimate | Spike 2 ([#71](https://github.com/intelligentRaji/minecraft-server/issues/71)) | **PASS** |
| **16** | Markdown rendering on Forge 1.20.1 (Modern UI vs. bundled parser) | Spike 1 ([#70](https://github.com/intelligentRaji/minecraft-server/issues/70)) | **PASS (Bundled parser)** |
| **17** | Forge 1.20.1 `jarJar` embedding of `mc-terminal-ui` & server no-op | Spike 6 ([#75](https://github.com/intelligentRaji/minecraft-server/issues/75)) | **PASS** |
| **HLD** | Client boot with `mc-ai-admin-cli.jar` present and `mc-core.jar` absent (`side="SERVER"`) | Spike 6 ([#75](https://github.com/intelligentRaji/minecraft-server/issues/75)) | **PASS** |

---

## Spike 1: Specs, Gemini Billing & Markdown Renderer Research ([#70](https://github.com/intelligentRaji/minecraft-server/issues/70))

*Completed: 2026-12-16*

### Check #4 — Gemini Paid-Tier Terms & Google Search Grounding Pricing
- **Account status:** Owner confirmed the Cloud Billing account is active (Paid Services tier).
- **Data handling (Confirmed — aligns with NFR `A2`):**
  - Under **Paid Services** (Gemini API Additional Terms of Service), Google **does not use** prompts, system instructions, cached content, files, or responses to train or improve Google products/models.
  - Prompts and responses are logged for a limited period strictly for Prohibited Use Policy abuse detection and legal compliance, walled off from training pipelines.
  - Under Grounding with Google Search on paid quota, additional debugging/testing processing follows Google's Data Processing Addendum (DPA).
- **Pricing (Confirmed — fits admin budget easily):**
  - **`gemini-3.5-flash-lite` token rates:** ~$0.30 / 1M input tokens, ~$2.50 / 1M output tokens. At the full daily P4 cap (200k input + 30k output), worst-case token spend is **~$0.135 per admin per day**.
  - **Grounding with Google Search:** **5,000 free search requests/month** (shared across Gemini 3+ models), then **$14.00 per 1,000 search queries** ($0.014/query), with a default safeguard cap of 1,500 RPD.
  - **Important billing detail:** Billing is **per individual search query** the model executes (one user prompt can trigger multiple queries). Our P4 per-admin web-query budget must therefore count individual `webSearchQueries`, not just turns.
  - **Owner decision for FRD (#79):** Set starting configurable web-query caps to **100 queries/day globally** and **40 queries/day per admin** (staying comfortably within the 5,000/month free tier with headroom). When hit, auto-disable `google_search` for the rest of the day while keeping `/ai` working with live server tools and `.mcai/` docs (shown in `/status`).
- **Compliance Caveat Discovered (Search Suggestions `renderedContent`):**
  - Google's Grounding with Google Search display terms require production apps to render `searchEntryPoint.renderedContent` (pre-styled HTML/CSS search chips) unchanged alongside grounded replies, with clicks navigating directly to Google Search without an interstitial screen.
  - **Impact on our Minecraft CLI:** A Forge GUI screen cannot natively render arbitrary HTML/CSS (`renderedContent`), and NFR `K9` intentionally adds a click-confirmation modal before opening external URLs.
  - **Decision / Action for FRD:** Keep `web_enabled` as a separate kill switch (configurable), clearly display `webSearchQueries` and grounding source links as attribution in the CLI, and document this known non-web/CLI terms tension for a private admin server in the FRD before enabling `web_enabled` in `prod`.

---

### Check #10 — `agent-plugins-spec` `plugin.json` Schema & Agent Skills Spec (`agentskills.io`)
- **Primary Schema Verified Directly from GitHub:**
  - Repository: `agentplugins/agent-plugins-spec`
  - File: `schemas/1.0.0/plugin.schema.json` (GitHub blob SHA: `8fed0e1fe45d0464aee880d3fbab228b71ecfc1e`)
  - JSON Schema Draft `2020-12`, `$id`: `https://agent-plugins.org/schemas/1.0.0/plugin.schema.json`
- **Key Schema Rules (for our Milestone 6 CI validator):**
  - **Closed root object (`additionalProperties: false`):** Only `$schema`, `name`, `version`, `description`, `author` (`name`/`email`/`url`, also closed), `homepage`, `repository`, `license`, `keywords`, and `extensions` are valid root fields.
  - **Required fields:** `$schema` (exact `const: "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"`) and `name` (`1–64` chars, regex `^(?!.*(?:--|\.\.))[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$`).
  - **Extensions (`extensions` + matching folder):** Keyed by reverse-domain identifier (e.g., `com.intelligentraji.mcai`) mapping to an arbitrary JSON object; spec requires compliant runtimes to ignore unknown extension namespaces and matching top-level extension directories.
  - **Vendor-ready:** Small (~1.4 KB), self-contained JSON schema — can be vendored verbatim into the repo (e.g., `ci/schemas/plugin.schema.json`) for offline CI validation.
- **Agent Skills Spec (`agentskills.io`) Verified:**
  - Folder structure: required `SKILL.md` (YAML frontmatter + Markdown body) + optional `scripts/`, `references/`, `assets/` (**100% matches** HLD §7.1 and ADK 1.39.1 `LoadSkillResourceTool`).
  - Frontmatter fields:
    - `name` *(required)*: `1–64` chars, lowercase `[a-z0-9-]`, must equal parent folder name.
    - `description` *(required)*: `1–1024` chars, non-empty.
    - Optional: `license`, `compatibility` (max 500 chars), `metadata` (string map), `allowed-tools` (experimental pre-approved tool list — confirmed we ignore at runtime and emit a CI warning per NFR 3.11).

---

### Check #16 — Markdown Rendering on Forge 1.20.1: Modern UI vs. Bundled Lightweight Parser
- **Evaluation of Modern UI (`ModernUI-Forge-1.20.1-*.jar`):**
  - **~24.6 MB universal jar** — forcing it as a mandatory `server-client` dependency would push ~25 MB onto **every player** (bigger than Create or Biomes O' Plenty) just so admins get Markdown in `/ai`.
  - **Global visual takeover:** Modern UI replaces Minecraft's entire font engine (FreeType SDF), tooltips, blur, and adds global shortcuts (`Ctrl+K` Action Center), plus can require manual shader tweaks (`linearSamplingA8Atlas`) with Oculus shaders.
  - **API churn:** Markdown package shifted from `ModernUI-Markdown` (`<= 3.11.1`) to `ModernUI-Markflow` (`>= 3.12.0`), adding fragile external Maven coupling.
- **Decision: Reject Modern UI — Build a Lightweight Bundled Parser Inside `mc-terminal-ui`.**
  - **Approach:** Bundle either a small custom parser (~250 lines, zero external deps) or `org.commonmark:commonmark` (~100 KB pure Java, zero transitive deps, embedded via `jarJar`) for the exact K8 Markdown subset (bold, italic, strikethrough, headings, lists, quotes, inline code, fenced code blocks, links, flattened tables; no images).
  - **Rendering:** Render directly inside `mc-terminal-ui`'s `Screen` using Minecraft's native `Font`, `Component`/`Style`, `Font.split()` wrapping, smooth scrolling, and `GuiGraphics.fill()` for code-block/quote backgrounds.
  - **Benefits:** Zero global impact on non-admin players, tiny jar size, full control over universal `§`/control-char stripping and K9 link safeguards, and 100% headless JUnit testability for parsing + line-wrapping layout.

---

## Spike 2: Google ADK 1.39.1 Python Experiments ([#71](https://github.com/intelligentRaji/minecraft-server/issues/71))

*Completed: 2026-12-16 against installed `google-adk==1.39.1` (`mc-ai-sidecar/.venv`) and live `gemini-3.5-flash-lite`.*

### Check #11 — `SkillToolset` Subclassing, `allowed-tools` & ADK 2.x Changes (PASS)
- `google.adk.skills.load_skill_from_dir()` cleanly loads `SKILL.md` with `allowed-tools: Bash Read` frontmatter (no error; parsed into `skill.frontmatter.allowed_tools` and safely ignored at runtime).
- Subclassing `SkillToolset` (`McaiSkillToolset`) cleanly swaps out ADK's `RunSkillScriptTool` for our custom `McaiRunSkillScriptTool` (zero `BaseCodeExecutor` required).
- Overriding `process_llm_request()` cleanly replaces ADK's default `"Executable scripts that can be run via bash"` instruction with Python-only wording.
- Confirmed `LoadSkillResourceTool` expects argument `file_path` starting with `references/`, `assets/`, or `scripts/` and rejects `resources/...` with `INVALID_RESOURCE_PATH`.
- **ADK 2.x migration note:** ADK 2.x shifts to a graph-based runtime with incompatible session storage schemas; ADK 2.14.0+ removes free-form shell strings from `RunSkillScriptTool` in favor of structured args — matching our `McaiRunSkillScriptTool` contract cleanly.

### Check #13 — Mod-Side Tool Bridge via `LongRunningFunctionTool` (PASS — Critical Gotcha Found!)
- **Decision:** ADK's native `LongRunningFunctionTool` is a clean fit for `ModToolBridgeAdapter` (pause turn → mod executes with S8/S1 checks → resume via `FunctionResponse`).
- **Critical ADK 1.39.1 gotcha proven in spike:** The Python stub passed to `LongRunningFunctionTool` **MUST return `None`**.
  - Returning a non-`None` dict (e.g., `{"status": "pending"}`) causes ADK to treat it as an initial response and **immediately burn a wasted second Gemini API call** before yielding.
  - Returning `None` emits exactly 1 event with `event.long_running_tool_ids = {call_id}` after 1 LLM call, pausing cleanly. Resuming with `types.Part(function_response=types.FunctionResponse(id=call_id, ...))` completes the turn cleanly.

### Check #14 (Part 1) — Session Resume via `InMemorySessionService.append_event` (PASS)
- Confirmed calling `create_session()` for an already-active `session_id` raises `AlreadyExistsError` — proving `delete_session()` eviction is mandatory before recreating on `/resume`.
- Confirmed `append_event()` reconstructs exact `(user, model, ...)` history into `LlmRequest.contents` for subsequent turns.

### Check #15 — `AgentEvaluator` & Custom Metrics (PASS — Packaging Catch!)
- Confirmed subclassing `google.adk.evaluation.evaluator.Evaluator` (`evaluate_invocations()`) cleanly supports our custom T5 normalized expected-output metric.
- **Packaging catch:** Base `google-adk` install does **not** include `google-adk[eval]` extras (`pandas`, `google-cloud-aiplatform[evaluation]`, `rouge-score`, `nltk`, `tabulate`, `gepa`), so importing `metric_evaluator_registry` raises `ModuleNotFoundError: No module named 'pandas'`.
- **Decision:** Place `google-adk[eval]` in an optional `[project.optional-dependencies] eval = [...]` group in `mc-ai-admin-sidecar/pyproject.toml` so the production Docker image stays lean without `pandas`/Vertex libs, while CI eval jobs install `--extra eval`.
- **Eval cost estimate (from live `gemini-3.5-flash-lite` run):** ~200–450 input + 50–120 output tokens per simple turn. A 50-case eval suite with `num_runs=3` (150 invocations, ~2,000 in + 200 out tokens each with full prompt/skills) costs **~$0.16 per full run** (~$0.65/month weekly), easily fitting a low spending cap.

### Checks #3 & #14 (Part 2) — `GoogleSearchTool` Multi-Tool Wiring & Live Grounding (PASS)
- **Offline wiring (PASS):** `LlmAgent(tools=[func_tool, GoogleSearchTool(bypass_multi_tools_limit=True)])` converts cleanly to `GoogleSearchAgentTool` alongside function tools.
- **Live `gemini-3.5-flash-lite` non-search turn (`"What is 2 + 2?"`) — PASS:**
  - `tool_calls=[]`, `grounding_metadata=None` (156 in / 1 out tokens). Cleanly sets `web_used = False` with zero false tainting.
- **Live `gemini-3.5-flash-lite` search turn (`"latest release version of Minecraft Forge for 1.20.1"`) — PASS:**
  - Parent agent called `google_search_agent` (step 1: `in=166, out=31`), then emitted final answer (step 3: `in=260, out=90`) with **`grounding_metadata` populated**:
    - `web_search_queries` **IS exposed**: `['Minecraft Forge 1.20.1 latest release version']` (enables exact per-query P4 counting for our 100/day & 40/day caps and verbatim A1 logging).
    - `grounding_chunks` **ARE redirect URLs**: `title='minecraftforge.net'`, `uri='https://vertexaisearch.cloud.google.com/grounding-api-redirect/...'`.
    - `search_entry_point` is present (`True`).
  - **UX & Accounting Takeaways for FRD/LLD:**
    1. For grounding source links, display `chunk.web.title` (e.g., `minecraftforge.net`) alongside the real host (`vertexaisearch.cloud.google.com — Google grounding redirect`) without auto-fetching/resolving redirects on the server.
    2. `google_search_agent` runs an internal sub-agent Gemini call whose tokens are not automatically summed into the parent event's `usage_metadata` — `WebGroundingAdapter` / plugin callbacks must aggregate sub-agent token usage toward P4 budgets.

## Spike 3: Docker Script-Runner Air-Gap Isolation on WSL2 ([#72](https://github.com/intelligentRaji/minecraft-server/issues/72))

*Completed: 2026-12-17 against WSL2 Docker (`python:3.12-slim`). Throwaway POC preserved locally on unmerged branch `spike/72-script-runner-isolation` (`41fb1e7`).*

### Check 12 — Air-Gapped `mc-script-runner` Hardening & Allowlist Enforcement (14/14 PASS)
- **Network Air-Gap (`script-runner-net`, `internal: true`) — PASS:**
  - Simulated `mc-ai-admin-sidecar` (attached to both `script-runner-net` and `external-net`) reached `http://mc-script-runner:8080/health` (`HTTP 200`, `uid: 10001`).
  - Inside `mc-script-runner`, all outbound internet attempts failed immediately:
    - DNS (`example.com`): `gaierror: [Errno -3] Temporary failure in name resolution`
    - Raw TCP (`1.1.1.1:443`, `8.8.8.8:53`): `OSError: [Errno 101] Network is unreachable`
    - HTTPS (`https://1.1.1.1`): `URLError: [Errno 101] Network is unreachable`
- **Baked Read-Only `.mcai/` Allowlist & Input Validation — PASS:**
  - Unknown `(plugin, skill, script)` ID → `HTTP 403`
  - Path traversal (`../../runner.py`) → `HTTP 403`
  - Symlink escaping skill root (`escape_link.py -> /etc/passwd`) → `HTTP 403`
  - Non-Python shell script (`evil.sh`) → `HTTP 403`
  - Raw code payload (`{"code": "..."}`) → `HTTP 400`
  - Verified SHA-256 hash matches build-time manifest and is returned with output.
- **Sibling Helper Imports, RO Rootfs & `tmpfs /tmp` — PASS:**
  - `greet.py` imported sibling `helper.py` cleanly with `cwd` scoped to the skill scripts directory and `PYTHONDONTWRITEBYTECODE=1` / `python3 -B`.
  - Writing to `/app/should_fail.txt` failed with `OSError: [Errno 30] Read-only file system`.
  - Writing to `/tmp` (`tmpfs: /tmp:rw,noexec,nosuid,nodev,size=16m`) succeeded, while executing a script in `/tmp` failed with `PermissionError: [Errno 13] Permission denied`.
- **Kernel Hardening & Resource Caps on WSL2 — PASS:**
  - `cap_drop: [ALL]` + `security_opt: [no-new-privileges:true]` + non-root `uid=10001` verified via `/proc/self/status`: `CapEff=0000000000000000`, `CapPrm=0000000000000000`, `NoNewPrivs=1`.
  - Zero secret env passthrough: container-level `RUNNER_INTERNAL_SECRET` did **not** leak into child scripts (`env_keys` limited to `LC_CTYPE`, `PATH`, `PYTHONDONTWRITEBYTECODE`, `TMPDIR`).
  - Per-call timeout (`2.0s`): 10 s sleep terminated cleanly at `2.0s` (`HTTP 408`).
  - Hard stdout cap (`4096 B`): 50 KB output truncated cleanly at `4096` bytes (`stdout_truncated: true`).
  - Concurrency semaphore (`2`): 4 concurrent requests returned `[200, 200, 429, 429]`.
  - `pids_limit: 64` (with `cpus: 0.5`, `mem_limit: 128m`): fork storm blocked cleanly at 59 child processes (`BlockingIOError: [Errno 11] Resource temporarily unavailable`) without crashing the runner.
- **Gotchas Caught for Milestone 6 Implementation:**
  1. Always set `PYTHONDONTWRITEBYTECODE=1` / `python3 -B` on both runner and child subprocesses so Python never attempts `__pycache__` writes on the read-only rootfs.
  2. Set `init: true` (or register an explicit `SIGTERM` handler) on `mc-script-runner` in Compose so container stop does not stall for Docker's 10 s `SIGKILL` timeout.

---

## Spike 4: Live Server IP & Whitelist Reality Check ([#73](https://github.com/intelligentRaji/minecraft-server/issues/73))

*Completed: 2026-12-17 via read-only inspection of `deploy/local/data/` and operator-approved read-only inspection of `deploy/prod/data/`.*

### Check 5 — Observed Player IP for `/ban-ip` (CRITICAL CATCH)
- **`local` (`mc-forge-local`, WSL2 Docker):** All observed joins appear as Docker bridge gateway IPs (`172.19.0.1`, `172.20.0.1`).
- **`prod` (`mc-forge-server`, WireGuard + Docker):** Across the last 20 log archives plus `latest.log`, **32 / 32 joins across 4 unique players** appeared as the single shared tunnel gateway IP **`10.100.0.1`**.
- **Impact:** Executing `/ban-ip <player>` on either environment would ban the shared gateway IP (`172.x.0.1` or `10.100.0.1`) and **lock out every player on the server**.
- **Decision:** **Disable `/ban-ip` in `/ai` v1** by placing `ban-ip` (and Paradigm aliases `ipban`, `tempipban`, `unipban`, `pardon-ip`) in the mod-side `deny` list by default. Use player-level `/ban` instead until real client IP forwarding (e.g., PROXY protocol or non-SNAT WireGuard routing) is deployed.

### Check 6 — Whitelist State (`local` & `prod`)
- **`local`:** `white-list=false`, `enforce-whitelist=false`, `online-mode=false`, `whitelist.json` has `0` entries.
- **`prod`:** `white-list=false`, `enforce-whitelist=false`, `online-mode=false`, `whitelist.json` has `0` entries.
- **Decision:** Treat whitelist as disabled by default on both environments; `/ai` tools must inspect live whitelist state rather than assuming enforcement is active.

---

## Spike 5: Forge Server — Brigadier Canonicalization, Selectors & Snapshot ([#74](https://github.com/intelligentRaji/minecraft-server/issues/74))

*Completed: 2026-12-17 against live `mc-forge-local`. Throwaway POC and 48-case pytest suite preserved locally on unmerged branch `spike/74-brigadier-canonicalization-snapshot` (`9769c66`, **48/48 passed**); untruncated 210-command sample snapshot (22,369 lines) preserved locally on `docs/74-brigadier-command-snapshot` (`c1f7eae`, deferred from repo until M1/M4).*

### Check 7 — Live Brigadier Tree & `describe_command` (PASS)
- **210 root commands** registered on `mc-forge-local`: `perm0=73`, `perm2_only=61`, `perm4_only=16`, plus **60 player-only / LuckPerms-gated commands** (e.g., Paradigm `/home` and overridden `/gamemode`) that return `canUse=false` for non-player console sources — confirming in-process Brigadier execution via the invoking admin's `CommandSourceStack` (No-RCON) is essential.
- Vanilla (`teleport`), `chunky` (71 usages), and `create` (44 usages) expose rich Brigadier usage trees, while **39 mod roots** — including all 6 LuckPerms roots (`lp`, `luckperms`, `perm`, `permission`, `permissions`, `perms`) and Paradigm Essentials (`tp`, `ban`, `ban-ip`, `ipban`, `tempipban`, `unipban`, `gamemode`, `enchant`, etc.) — register only a single greedy `StringArgumentType` (`[<args>]` / `<arguments>`), confirming baked `.mcai/` `SKILL.md` + `references/` docs are required for greedy-string mods.

### Check 9 — Canonicalization, Selector Resolution & `/execute` Chains (PASS)
- **Redirects & Namespaces:** Only **5 true Brigadier redirects** exist on the live server (`dynamictrees->dt`, `tf->twilightforest`, `tffeature->twilightforest`, `tm->teammsg`, `xp->experience`). Forge 1.20.1 does not register mod-namespaced roots (`/forge:tps`, `/paradigm:ipban` fail closed with `parse_ok=false`).
  - **Decision (Static Alias Map):** Production `CommandCanonicalizer` combines `node.getRedirect()` + `minecraft:` namespace stripping + a static alias map (`tp`/`tphere` → `teleport`; `lp`/`perm`/`perms`/`permission`/`permissions` → `luckperms`; `ipban`/`tempipban`/`unipban`/`pardon-ip` → `ban-ip` family; `gmc`/`gms`/`gma`/`gmsp`/`creative`/`survival`/`adventure`/`spectator` → `gamemode`; `gl` → `grieflogger`; `c` → `create`).
- **Additional Dangerous Mod Commands Caught:**
  - **Deny by default:** `ban-ip`, `ipban`, `tempipban`, `unipban`, `pardon-ip` (per Spike 4), **`sudo`** (Paradigm — executes commands as another player, S1 escalation risk), and **`restart`** (Paradigm — equivalent to `stop`).
  - **Tier 3 confirmation:** **`ccl killall`** (CodeChickenLib — selector-less mass entity kill).
- **Read-Only Selector Resolution:** Side-effect-free `EntitySelector.findEntities()` works cleanly on the live server thread (`kill @e[type=minecraft:item]` resolved 133 items without killing any; `teleport @e[distance=..100]` resolved 16 entities including Create `super_glue`; multi-selector `teleport @a @p` and 4-selector `/execute` chains parsed cleanly; malformed `@e[invalid=1]` failed closed).
  - **Decision (Multi-Type Selector Resolver):** Also inspect **`GameProfileArgument.Result`** (`op @a`, `deop @p`, `whitelist add @a`) and **`ScoreHolderArgument.Result`** (`scoreboard`) alongside `EntitySelector`.
  - **Decision (Universal Greedy-String Selector Rule):** In Java, if a command has a greedy `StringArgumentType` child and its raw arguments contain `@a`, `@e`, `@p`, `@r`, or `@s`, automatically escalate to **Tier 3** (no per-plugin `greedy_arg_hints` needed).
- **`/execute` Chain Safety:** Inspect `depth == 0` (1-modifier chains) as well as deeper nodes; treat `summon`, `store`, `as`, `at`, `positioned`, `in`, `if`, `unless`, `on`, `rotated`, `facing`, `anchored`, and `align` as Tier 3 triggers; strip inner `minecraft:` after `run`; propagate `deny` across nested `execute ... run execute ...` hops.
- **S7 Syntax Caveat:** `/teleport @a not_a_coord` parses as valid syntax (`<destination>` accepts player-name strings); syntax validation does not replace target-existence checks.
- **`.mcai/` Plugin Contract Decision:** Keep **all** `deny` / Tier 1–3 policy strictly in server-owned config (never in plugins). Third-party `.mcai/` plugins provide only `SKILL.md` + `references/` + optional `aliases` (and optional eval cases).

---

## Spike 6: Forge Client — Jar-in-Jar, Key Capture & Chunked `/resume` ([#75](https://github.com/intelligentRaji/minecraft-server/issues/75))

*Completed: 2026-12-17 via JUnit 5 (`7/7` passed), live `mc-forge-local` boot, and live Windows Modrinth Forge 1.20.1 client session. Throwaway POC preserved locally on unmerged branch `spike/75-forge-client-jarjar-resume` (`e40749d`).*

### Checks 1 & 17 + HLD Client Boot Check — Jar-in-Jar, Dist Isolation & ModSync (PASS)
- **Critical Gradle `jarJar` Gotcha Caught:** `jarJar(project(':mc-terminal-ui'))` defaults to `transitive = true`, which embeds 100+ transitive Forge/LWJGL/Netty jars (producing an **88 MB** fat jar). Setting **`transitive = false`** produces a clean **53 KB** `mc-ai-admin-cli-0.1.0.jar` containing only `META-INF/jarjar/mc-terminal-ui-0.1.0.jar` (7.5 KB) and `META-INF/jarjar/metadata.json` (`"isObfuscated": true`, `"range": "[0.1.0,)"`).
- **SRG Reobfuscation:** Wiring `tasks.named('jarJar') { dependsOn ':mc-terminal-ui:reobfJar'; finalizedBy 'reobfJarJar' }` SRG-reobfuscates both outer and embedded jars (verified via `javap`: `m_7856_`, `m_7933_`, `m_88315_`).
- **Dedicated-Server No-Op & `mc-core` Linkage:** `mc-forge-local` booted cleanly (`Done (2.174s)!`), loaded both `mcterminalui` and `mcaiadmincli` from the single jar, ran `mcterminalui` as a dedicated-server no-op without loading any client classes, and verified `mc-core` linkage (`verified mc-core modId=mccore`).
- **Client Boot with `mc-core.jar` Absent:** Declaring `mccore` with `mandatory=true`, `side="SERVER"` in `META-INF/mods.toml` and isolating all `com.intelligentraji.mccore.*` calls inside `ServerBootstrap` behind `if (FMLEnvironment.dist == Dist.DEDICATED_SERVER)` allowed the Windows client to boot cleanly with `mc-core.jar` absent.
- **ModSync Delivery & Missing/Mismatched Client Rejection:**
  - Before syncing, Forge 1.20.1 rejected the client on join (`Channels [mcaiadmincli:spike6] rejected their client side version number` → `Connection closed - mismatched mod channel list`).
  - After syncing against local `modsync-api`, ModSync delivered `mc-ai-admin-cli-0.1.0.jar` automatically from `server-client` (without `mc-core.jar`), both mods appeared in the Forge Mods list, and joining succeeded.

### Check 2 — CLI Keyboard Capture (PASS)
- Overriding `Screen.keyPressed()` in `mc-terminal-ui` to intercept `Shift+Tab` (`GLFW_KEY_TAB && Screen.hasShiftDown()`), `Up`/`Down` arrows, `Enter`/`KP_ENTER`, and digits `1`–`5` (when the prompt `EditBox` is empty) before delegating to `EditBox` — plus consuming empty-input digits `1`–`5` in `charTyped()` — captured all keys cleanly with zero leakage to gameplay or other installed client mods.

### Check 8 — Chunked >32 KB Upload, HMAC Signing & Token Budget (PASS)
- **Validated Transport Constants:**
  - `MAX_CHUNK_BYTES = 24 * 1024` (24 KB — safely under MC 1.20.1's 32,767 B C→S custom payload limit).
  - `MAX_UNCOMPRESSED_BYTES = 1024 * 1024` (1 MB hard cap enforced both on `declaredUncompressedSize` and during streaming `boundedGunzip` to stop zip bombs).
  - `MAX_CHUNKS = 64`, single in-flight upload per admin, bounded assembly timeout (`10–15 s` in prod; tested at `5 s` in spike) with `ServerTickEvent` sweep and `PlayerLoggedOutEvent` cleanup.
  - All error paths return typed `AssemblyResult.error(...)` and send an S→C in-CLI error packet without throwing into Netty (**never disconnects** the player).
- **Live End-to-End Measurement (`mc-forge-local` ↔ Windows Client):**
  - Valid server-signed transcript: **`raw=90,812 B`** (~88.7 KB, nearly 3× MC's 32,767 B limit) → **`gzip=29,373 B`** across **2 chunks** (≤24 KB each), **162 turns**, **`estTokens=10,019`** (~1% of Gemini's 1M context window — well within P4 daily budget).
  - All 5 live tests passed with zero disconnects: valid ~90 KB HMAC-signed upload, oversized (>1 MB), corrupted gzip, tampered HMAC (`webTainted` flipped), and 5 s incomplete-upload timeout.
  - Deterministic JUnit 5 suite (`ResumeAssemblyManagerTest`, 7/7 passed) additionally verified zip-bomb abortion (1.2 MB repeated bytes compressed to <2 KB), wrong owner UUID, wrong environment, and logout buffer cleanup.

---

## Summary of FRD Inputs & HLD/NFR Adjustments (for Sub-Epic #69)

The following spike-proven adjustments feed directly into the Milestone 0 FRD (`#77`–`#80`):

| Area | Adjustment / Contract Locked by Spikes | Source | Target FRD |
| :--- | :--- | :---: | :---: |
| **Web Grounding Budget & UX** | Starting caps: **100 queries/day global**, **40 queries/day per admin** (counting individual `webSearchQueries`). Auto-disable web search for rest of day when hit. Display `chunk.web.title` + `vertexaisearch.cloud.google.com` redirect label; aggregate sub-agent token usage into P4; keep `web_enabled` kill switch for Search Suggestions terms caveat. | Spikes 1 & 2 | `#79` |
| **Markdown Renderer** | Reject Modern UI (~24.6 MB). Bundle lightweight parser (`~250` LOC custom or `commonmark`) inside `mc-terminal-ui` rendered with native `Font` / `GuiGraphics`. | Spike 1 | `#78` |
| **ADK Tool Bridge & Evals** | `LongRunningFunctionTool` stub **must return `None`**. Call `delete_session()` before `create_session()` + `append_event()` on `/resume`. Put `google-adk[eval]` in optional `[eval]` extra. | Spike 2 | `#79`, `#80` |
| **Script Runner Hardening** | Set `PYTHONDONTWRITEBYTECODE=1` / `python3 -B` and `init: true` on `mc-script-runner` in Compose alongside `internal: true` network, RO rootfs, `tmpfs /tmp` (`noexec`), `cap_drop: ALL`, `NoNewPrivs=1`, `pids_limit: 64`. | Spike 3 | `#79`, `#80` |
| **`/ban-ip` Policy** | **Deny `ban-ip` (and Paradigm aliases `ipban`, `tempipban`, `unipban`, `pardon-ip`) by default in v1** due to shared NAT/WireGuard gateway IPs (`172.x.0.1` / `10.100.0.1`). | Spike 4 | `#78` |
| **Brigadier & `.mcai/` Contract** | Static alias map + multi-type selector resolver (`EntitySelector` + `GameProfileArgument` + `ScoreHolderArgument`) + universal greedy-string selector escalation to Tier 3 + deny `sudo`/`restart` + Tier 3 `ccl killall` + inspect `/execute` `depth == 0`. Keep all `deny`/tier policy server-owned; `.mcai/` plugins supply only `SKILL.md` + `references/` + optional `aliases`. | Spike 5 | `#78`, `#79` |
| **Forge `jarJar` & Chunked Net** | Require `transitive = false` on `jarJar(project(':mc-terminal-ui'))` + `reobfJarJar`; strict `SimpleChannel` `PROTOCOL_VERSION::equals`; `mccore` `side="SERVER"`; chunked resume constants `24 KB` chunks / `1 MB` uncompressed cap / `64` max chunks / `10–15 s` timeout / streaming `boundedGunzip`. | Spike 6 | `#78` |
