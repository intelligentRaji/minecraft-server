# Milestone 0 Spike Findings: In-Game AI Admin Helper (`/ai`)

> **Tracks:** NFR Section 6 Verification Checklist (#1–#17) & Milestone 0 Spikes ([Epic #68](https://github.com/intelligentRaji/minecraft-server/issues/68))  
> **Companion Documents:**
> - [minecraft_ai_admin_helper_nfr.md](./minecraft_ai_admin_helper_nfr.md)
> - [minecraft_ai_admin_helper_hld.md](./minecraft_ai_admin_helper_hld.md)
> - [minecraft_ai_admin_helper_plan.md](./minecraft_ai_admin_helper_plan.md)

---

## Status Summary (All 17 NFR Section 6 Checks)

| Spike | NFR §6 Checks | Status | Key Outcome / Decision |
| :--- | :--- | :---: | :--- |
| **Spike 1** ([#70](https://github.com/intelligentRaji/minecraft-server/issues/70)) | #4, #10, #16 | **Done** | Paid billing = no training; Search Suggestions HTML caveat noted; `plugin.schema.json` verified & vendor-ready; **reject Modern UI → build custom lightweight Markdown parser in `mc-terminal-ui`**. |
| **Spike 2** ([#71](https://github.com/intelligentRaji/minecraft-server/issues/71)) | #3, #11, #13, #14, #15 | **Done** | All 5 ADK `1.39.1` checks passed (offline + live `gemini-3.5-flash-lite`): `SkillToolset` subclass works; `LongRunningFunctionTool` must return `None`; `append_event` works; `web_search_queries` exposed; source URLs are `grounding-api-redirect` (use `chunk.web.title` + redirect label); `google-adk[eval]` in optional `[eval]` extra; eval cost ~$0.16/full run. |
| **Spike 3** ([#72](https://github.com/intelligentRaji/minecraft-server/issues/72)) | #12 | Pending | — |
| **Spike 4** ([#73](https://github.com/intelligentRaji/minecraft-server/issues/73)) | #5, #6 | Pending | — |
| **Spike 5** ([#74](https://github.com/intelligentRaji/minecraft-server/issues/74)) | #7, #9 + snapshot | Pending | — |
| **Spike 6** ([#75](https://github.com/intelligentRaji/minecraft-server/issues/75)) | #1, #2, #8, #17 | Pending | — |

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
*Pending.*

## Spike 4: Live Server IP & Whitelist Reality Check ([#73](https://github.com/intelligentRaji/minecraft-server/issues/73))
*Pending.*

## Spike 5: Forge Server — Brigadier Canonicalization, Selectors & Snapshot ([#74](https://github.com/intelligentRaji/minecraft-server/issues/74))
*Pending.*

## Spike 6: Forge Client — Jar-in-Jar, Key Capture & Chunked `/resume` ([#75](https://github.com/intelligentRaji/minecraft-server/issues/75))
*Pending.*
