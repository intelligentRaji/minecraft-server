# Non-Functional Requirements: In-Game AI Admin Helper (`/ai`)

> **Companion To:**
> - [minecraft_ai_guide_tdd.md](./minecraft_ai_guide_tdd.md)
> - [minecraft_issue_reporter_tdd.md](./minecraft_issue_reporter_tdd.md)
> - [minecraft_ai_messaging_and_storage_tdd.md](./minecraft_ai_messaging_and_storage_tdd.md)
> - [minecraft_ai_doc_curator_tdd.md](./minecraft_ai_doc_curator_tdd.md)
>
> **Target Platform:** Minecraft Forge 1.20.1 (`server-client` mod `mc-ai-admin-cli`) + Python 3.12 / Google ADK service  
> **Interface:** In-game CLI provided by the `mc-ai-admin-cli` client mod, opened with the `/ai` command (admins only)  
> **Status:** Agreed, revised on 2026-12-13 for the client mod in v1, client-stored settings, client-side conversation history, the agent plugin system (`.mcai/`), the plugin curator, skill scripts, and the ADK framework choice. Details not yet confirmed by the owner are defaults in section 5. Section 6 lists the technical checks to run before relying on specific assumptions.

---

## 1. Purpose & Scope

The AI admin helper lets server admins describe a task in natural language (for example "give qepeq 32 diamonds") instead of remembering Minecraft, LuckPerms, and Paradigm command syntax. The AI reasons about the request, consults curated knowledge, and proposes commands. The Forge mod validates and executes them.

The helper is also **conversational**: admins can ask what a command does, how a mod or LuckPerms group works, or what the server's current state is, and get an answer without any command being run. Answering and acting share one CLI entry point and one conversation (see [3.8](#38-conversational-assistance--knowledge)).

**Terminology.** A **plan** is the ordered list of commands the AI proposes for one request. Nothing in it has run yet; the mod validates, classifies, previews, and executes it as one unit. An **answer** is text only. A turn can produce an answer, a plan, or both. A **conversation** is one admin's continuous exchange with the helper (see K11).

**Names (Agreed).** The mod is `mc-ai-admin-cli`: one `server-client` jar with server, client, and network packages. The generic terminal UI is a separate Forge mod, working name `mc-terminal-ui`, embedded in `mc-ai-admin-cli` via Forge Jar-in-Jar (`jarJar`) and inactive on dedicated servers. Its permission node is `mcaiadmin.use`. The service is `mc-ai-admin-sidecar`.

* **In scope:** security, safety, confirmation, performance, availability, the mutation log, privacy, deployment isolation, testing, tool-evolution constraints, the client experience and settings, conversation persistence, and the agent plugin system.
* **Out of scope (next document):** functional requirements such as the CLI command surface, the tool catalogue, prompts, and response schemas.
* **Out of scope (future):** a code execution sandbox for the agent and other deferred items; see [section 7](#7-future-work-out-of-scope).
* **Hard constraint:** the admin helper (the mod and `mc-ai-admin-sidecar`) must **never** have permission to modify anything in the `minecraft-server` repository. It is an assistant for admins, not a development agent. The one related capability is the separate plugin curator (X7), which may only propose changes to `.mcai/**` as pull requests that a human reviews and merges (any future Phase 2 expansion to tool-code paths under T1 requires an explicit human-approved repo and CI policy change).

---

## 2. Architectural Premises

1. **No RCON.** The mod runs inside the server and executes commands through the server command dispatcher. The target environment (`local` or `prod`) is implicit: the mod only acts on the server it is installed on.
2. **The service proposes, the mod disposes.** The AI service returns plans containing command strings. The mod parses, classifies, confirms, and executes them. The AI service never executes anything.
3. **Split by trust domain (Agreed).** The existing player-facing `mc-ai-sidecar` keeps `/issue` and the planned `/ask` (GuideBot). The admin helper runs as a separate container and image, `mc-ai-admin-sidecar`.
4. **No gateway or BFF for now (Agreed).** There is one client (the Forge mod) on a private Docker network, and cross-cutting policy differs per feature. Revisit when a second client type appears, when anything outside the Docker network needs access, or when the mod must manage four or more AI endpoints. Keep each service API versioned (`/api/v1/...`) with its own authentication so a gateway can be added later without changing services.
5. **Shared libraries, not shared processes (Agreed).** Extract only plumbing and mechanisms, never secrets or feature policy, and only when a second consumer exists:
   * `mc-service-common`: token guard, settings base, `/health`, logging, rate-limit building blocks (extract when `mc-ai-admin-sidecar` is written).
   * `mc-ai-knowledge`: embedding provider, hybrid `sqlite-vec` + FTS5 index, chunking, and a generic proposal-queue + scheduled-curator framework (extract when the second consumer, Guide docs index or tool registry, is built).

6. **Two Forge mods, delivered in one mandatory `server-client` jar via Jar-in-Jar (Agreed).** `mc-ai-admin-cli` is a `server-client` mod with `server`, `client`, and `net` packages, so the protocol versions of its two sides cannot drift. The generic terminal screen is a separate Forge mod and Gradle subproject, working name `mc-terminal-ui`, with no network code and no knowledge of the AI, plans, or confirmation (see [3.9](#39-client-experience--settings)). Because ModSync only syncs `server-client` automatically (`client-only` is opt-in recommended), `mc-terminal-ui` guards all client classes behind a client-dist check so it is a safe no-op on dedicated servers and is embedded inside `mc-ai-admin-cli.jar` via Forge 1.20.1 Jar-in-Jar (`jarJar`). Every player receives both through ModSync's standard `server-client` sync with guaranteed version lockstep and no ModSync schema changes. `mc-core` stays server-only, and the server side of `mc-ai-admin-cli` depends on it (prerequisite: generalize `mc-core`'s `SidecarConfig`, which currently hardcodes `AI_SIDECAR_URL`/`AI_SIDECAR_TOKEN` and a 60 s timeout ceiling, to support per-service endpoint configuration). The player's client is untrusted: it displays state, stores preferences, and sends decisions as packets, while the server validates everything.
7. **Google ADK is the service framework (Agreed).** `mc-ai-admin-sidecar` uses Google ADK, as `mc-ai-sidecar` does (locked at 1.39.1). The Antigravity SDK (`google-antigravity`, alpha `0.1.x`) was evaluated and not chosen: it is alpha, its defaults are coding-agent tools (files, shell, web) that would have to be disabled, its documentation does not state Docker support or grounding-metadata access, and ADK already provides skills, sessions, and built-in Google Search grounding. The mod-to-service API (plans and answers) stays framework-neutral so the framework can be replaced. Details in [3.11](#311-framework-and-adk-mapping).
8. **Agent plugins in `.mcai/` (Agreed).** The agent's rules, skills, docs, and agents are packaged as plugins following the agent-plugins-spec, live in a repo folder `.mcai/`, and are baked into the image by CI. Users write them directly. A separate curator may update them only through pull requests. See [3.10](#310-agent-plugins--extensibility).

```text
Forge server (mc-core: per-service endpoint config)
   ├── /issue, /ask ──►  mc-ai-sidecar        (player-facing: untrusted input, shared index/embeddings)
   └── /ai (CLI)    ──►  mc-ai-admin-sidecar  (admin-facing: no GitHub, no docs write, calls only Gemini)
                              └── skill scripts ──►  mc-script-runner  (no internet, no secrets, baked scripts only)

.mcai/ plugins ──► CI validates ──► baked into mc-ai-admin-sidecar (all plugins) and mc-script-runner (scripts allowlist, RO)
mc-plugin-curator (separate daemon, PR-only GitHub credentials) ──► pull requests changing .mcai/** only

             services depend on ──►  mc-service-common  (plumbing only)
```

---

## 3. Requirements

### 3.1 Security & Authority

| ID | Requirement | Status |
| :--- | :--- | :--- |
| **S1** | **The AI acts as the invoking admin, never as console.** Commands run with the admin's own `CommandSourceStack`, so the AI can never do more than that admin could type by hand. There is no console or RCON mode. | Agreed |
| **S2** | Opening the CLI with `/ai` and every request from it require the permission node `mcaiadmin.use`, granted through LuckPerms and re-checked on every request. `owner` and `admin` receive it through their `*` wildcard, and `moderator` is granted it explicitly (Agreed). Because of S1, a moderator can only run what their own permissions allow. | Agreed |
| **S3** | **No repo access.** The `mc-ai-admin-sidecar` and `mc-script-runner` containers have no repo mount, no git credentials, no Docker socket, and no host filesystem access. Their tools are an explicit allowlist. The only component with GitHub credentials is the plugin curator (X7), which is separate, can only open pull requests, and is limited by CI to `.mcai/**` (unless explicitly widened by humans for Phase 2 tool paths under T1). | Agreed |
| **S4** | **Process isolation (option C).** `mc-ai-admin-sidecar` is a separate container and image from `mc-ai-sidecar`, with its own token, its own Gemini key or project, and no GitHub secrets or GitHub code. See [3.5](#35-isolation--deployment). | Agreed |
| **S5** | **Command policy is enforced in the mod, not in the prompt.** See [3.2](#32-confirmation-policy--modes). | Agreed |
| **S6** | **Prompt-injection resistance.** Player names, chat, signs, item names, and command output are untrusted data. Only the invoking admin's text is treated as instructions. **Accepted v1 tradeoff (decision 29):** player-written text does not taint a conversation in v1, so indirect prompt injection in `accept`/`auto` modes when reading player-controlled data is mitigated by prompt framing, A2 free-text NBT stripping, and mod-side tier/argument rules (3.2) rather than automatic tainting. | Agreed |
| **S7** | Every proposed command is parsed against the live Brigadier command tree before the admin sees it. Unparseable or hallucinated syntax is rejected, not shown. | Agreed |
| **S8** | **Mod-side tools check permissions too.** S1 covers commands, but tools the mod runs itself (the config reader, `describe_command`, status, usage data) act with server privileges. Each such tool checks its own permission node for the invoking player (for example `mcaiadmin.tool.config`), so a moderator cannot read through the AI what they could not read otherwise. Default: the config reader is limited to `owner` and `admin`. | Agreed |

### 3.2 Confirmation Policy & Modes

The mod, never the model, assigns a tier to each parsed command. Classification is by static allowlist of command root and subcommand, with a **default of Tier 3**: a command that is not listed in Tier 1 or Tier 2 is Tier 3 and its warning says "UNCLASSIFIED: impact unknown" (Agreed). The `deny` list can still block any command entirely.

| Tier | Behavior | Examples |
| :--- | :--- | :--- |
| **1. Read** | Runs immediately. Output is returned to the model. | `list`, `lp user <x> info`, `whitelist list`, `data get`, `time query`, `seed` |
| **2. Confirm** | Exact preview; the admin chooses Allow or Deny, or types `confirm` or `cancel`. | `give`, `tp`, `gamemode`, `effect`, `time set`, `weather`, `say`, `whitelist add/remove`, non-privileged `lp` user changes (single non-wildcard nodes or cosmetic metadata), `team`, `scoreboard` writes |
| **3. High impact** | Always requires explicit confirmation, in every mode. `accept`, `auto`, and `allow` rules never skip it. The preview carries a **HIGH IMPACT WARNING** with an explanation of why the command is high impact and how to undo it (see rules 6-9). | `stop`, `op`, `deop`, `ban`, `ban-ip`, `pardon`, `whitelist off`, `save-off`, `reload`, `function`, `schedule function`, command-block placement/summoning, mass-removal selectors, privileged `lp` changes (any `*`, `luckperms.*`, or `mcaiadmin.*` grant; group/parent membership changes such as `parent add/set/addtemp`; `bulkupdate`/`import`/`applyedits`; and changes touching `default`, `owner`, or `admin` groups), `gamerule`, `difficulty`, and `kick` (in all environments, since static mod configs under `server/mods/<slug>/configs/` are shared between `local` and `prod`), and unclassified commands |

Classification rules:

1. Classify the **parsed** command, not the raw text. Before matching `deny`/`ask`/`allow` rules or tier allowlists, resolve Brigadier redirects/aliases (for example `tp` to `teleport`, `lp`/`luckperms`/`perm`) and canonicalize namespaces (`minecraft:stop` to `stop`) so aliases and namespaces cannot bypass `deny` or tier rules. For `execute ... run <cmd>`, a **`deny`** inner command blocks the entire command; otherwise it takes the highest tier of anything inside it, and is Tier 3 when the inner command is unclassified.
2. **Argument escalation (Agreed).** The command name does not show a command's blast radius (`give qepeq ... 32` and `give @a ... 2000000` share a root), so the mod also inspects the arguments in the S7 parse tree:
   * **Rules** match selectors (`@a`, `@e`), numeric limits (item counts, effect duration, `fill` or `clone` volume), the number of resolved targets, and high-risk block/entity/NBT arguments (command blocks such as `command_block*` and `command_block_minecart`, signs/books/items with `run_command` clickEvents, and abusive or oversized NBT such as extreme enchantment levels). Each rule either **raises the tier** (normally Tier 2 to Tier 3) or **adds a warning** and keeps the tier.
   * **Escalation only goes up.** No rule or argument can lower a tier. For `execute ... run`, a selector in the `execute` prefix applies to the inner command.
   * **Syntax sets a floor and resolved count can only raise it.** A broad selector such as `@a` or `@e` escalates by its syntax. A rule may also escalate when a selector resolves to N or more targets, so a narrow-looking selector such as `@e[type=cow]` that matches hundreds of entities is still caught.
   * **Targets are resolved by the mod**, on the server thread with the admin's own source (S1), never by the model. The preview lists the names for players, and for other entities the counts by type.
   * **Re-resolution at execution (Agreed).** The mod resolves the targets again when the plan is about to run. If the target count has grown past a rule's limit **or the resolved set of player UUIDs has changed** since the preview (preventing silent player substitution with selectors such as `@p` or positional `@a[distance=..10]`), the plan is not run and the admin is asked again with the new targets.
   * **Configuration.** The rules, thresholds, and the raise-or-warn choice live in the mod's static config under `server/mods/<slug>/configs/`, with each non-default value documented in `schema.py` with its default and reason. Thresholds are set during implementation (section 5).
   * This is the general mechanism behind the "mass-removal selectors" entry in the Tier 3 row.
3. A multi-command plan is confirmed as one unit and takes the highest tier of its commands.
4. The confirm preview shows the exact commands, resolved targets, a plain-language effect, the identity it will run as, and an expiry. A decision is bound to a plan ID; a changed plan needs a new confirmation.
5. A Tier 2 plan produced in a conversation tainted by web grounding is never run without confirmation, whatever the mode (see K10).
6. **High-impact warning (Agreed: Tier 3 always asks, with a warning and an explanation).** A Tier 3 plan is shown as a visually distinct HIGH IMPACT WARNING block with the exact command(s), the resolved targets, an explanation of why the command is high impact, and the undo path where one exists. The explanation comes from a static catalog owned by the mod, per command and per rule, and not from the model, because model-written text can be wrong or manipulated. Any model commentary is secondary and labeled as such. (Agreed)
7. **Confirmation mechanics (Agreed).** The CLI presents each pending plan, and the admin's decision travels to the server as a packet bound to the plan ID. Tier 2 preselects `[Allow]`, with `[Deny]` as the other option, chosen with the keyboard (arrow keys, number keys, or Enter). Tier 3 preselects nothing and is confirmed by typing `confirm`. Typing `cancel` cancels either tier. These are plain words typed in the CLI prompt, not chat commands: there is no `/ai confirm` or `/ai cancel`. The client recognizes them only while a plan is pending for that admin and only when they are the entire input (case-insensitive); in any other case the text is an ordinary message to the AI. The client turns the word into a decision packet. The server accepts decisions only as packets from the client mod and never from chat or commands, so click events on signs or books and anything the AI outputs cannot confirm a plan. A decision applies only to the plan currently pending for that admin and expires per Z1.
8. **Standalone plans (Agreed: strict).** Each Tier 3 command is its own plan, so its warning is the only thing on screen and cannot be buried in a batch. A request that needs several Tier 3 commands becomes a queue of plans confirmed one at a time, in order; cancelling one discards the rest of the queue (Agreed).
9. **Tainted conversations (Agreed).** Tier 3 commands may run in a conversation tainted by web grounding (K10), with the same confirmation plus an extra line in the warning: "This conversation used web content; the command may have been influenced by it." The owner declined blocking them.
10. **IP ban guard (Agreed).** `ban-ip` is limited to online players in v1 (Agreed). The mod refuses to run it for private, loopback, or internal addresses (for example Docker, WireGuard, or CGNAT ranges), and the warning shows how many known accounts share the address. Before enabling IP bans, verify on `local` and `prod` which address the server actually sees for a test connection.
11. **Tier 3 confirmation switch (Agreed).** Tier 3 confirmation can be disabled only by a server-wide setting in the helper mod's static config under `server/mods/<slug>/configs/` (default: enabled). It is never per player or per admin, and no mode, `allow` rule, in-game command, or the AI can change it. Changing it follows the repo's static-config workflow (edit on `local`, ship to `prod` through `main` and the baked image). If an admin asks the AI to turn it off, the AI declines and explains that the static config has to be changed through that workflow; it has no tool to edit configs. A non-default value must be documented in the config's `schema.py` with its default and the reason. While disabled, Tier 3 commands follow the admin's current mode (`ask`, `accept`, or `auto`, just like Tier 2—they do not bypass `ask` mode), the HIGH IMPACT warning is still printed, the command is still written to the mutation log, `deny` still blocks, and a web-tainted conversation still asks for confirmation (Agreed).

**Modes (Agreed, modeled on Claude Code's permission modes):**

* Per-admin mode, changed in the CLI with **Shift+Tab**, which cycles `ask`, `accept`, `auto`, and back to `ask` (as in Claude Code and Gemini CLI), or set directly with `/settings` (Agreed). Modes above the server's ceiling are skipped. The **default start mode is `accept`** (Agreed), and an admin can store a different start mode as a client preference in `/settings` (see [3.9](#39-client-experience--settings)). `ask` asks for every Tier 2 plan; `accept` runs only Tier 2 plans that match an `allow` rule and asks for the rest; `auto` runs every Tier 2 plan unless an `ask` or `deny` rule matches. In every mode Tier 1 runs, Tier 3 always asks, and a web-tainted conversation asks for every Tier 2 plan. A mode change is sent to the server as a packet, and the server applies it only if it is within the ceiling and the admin still has `mcaiadmin.use`.
* Config rules with `allow`, `ask`, and `deny` lists of command patterns. Precedence is **deny > ask > allow**.
* **Invariants (Agreed):** Tier 3 confirmation and `deny` can never be relaxed by any mode, `allow` rule, in-game command, or per-admin setting (`deny` still blocks the command entirely). The one exception is the server-wide static config switch in rule 11. Modes only relax Tier 2. The server config sets a **ceiling**, currently `auto` in every environment (Agreed), so no environment is capped below the top mode. Admins can choose any mode up to the ceiling, and a lower ceiling would be enforced by the server whatever the client asks for. The current mode resets to the admin's start mode (the stored client preference, or `accept` when none is stored) on logout and server restart, so an `auto` chosen with Shift+Tab or `/settings` for the current session lasts only until logout or restart. An `auto` start mode takes effect only because the admin stored it as a preference.
* **Self-protection (Agreed):** CLI commands (`/settings`, `/status`, `/web`, `/new`, `/list`, `/resume`, `/delete`, `/exit`), the mode key, and decisions are client features that send packets, not Minecraft commands. The AI has no way to send them, so it cannot change modes, turn web on or off, or confirm or cancel its own plans. Any plan command whose root is `ai` is denied, and a CLI command written into a plan fails the S7 parse like any unknown command.

| ID | Requirement |
| :--- | :--- |
| **Z1** | Pending plans expire after 60 seconds, are bound to the admin who created them, and are cleared on logout. |
| **Z2** | Plans are capped at 30 commands (configurable), and the agent's tool loop is capped in steps (value set during implementation). |
| **Z3** | Mutating actions report what changed and, where practical, how to undo it. |

### 3.3 Performance & Availability

| ID | Requirement |
| :--- | :--- |
| **P1** | The server tick is never blocked. LLM calls are asynchronous; commands execute on the server thread in small slices. |
| **P2** | Hard timeouts apply, with a "thinking" indicator in the CLI. |
| **P3** | If the service or Gemini is unavailable, only the AI helper fails, with a clear message. The server and all normal commands are unaffected (fail closed). |
| **P4** | Rate limits and token budgets apply per admin and globally, separately from `/issue` and `/ask` quotas. Starting per-admin values (Agreed, configurable): **200,000 input tokens and 30,000 output tokens per day**. The global budget and the per-admin web-query budget are set during implementation. When a budget is used up, the AI says so; typed commands keep working. |

### 3.4 Audit & Data Handling

| ID | Requirement | Status |
| :--- | :--- | :--- |
| **A1** | **Mutation log** written by the **mod** (never by the AI service) so the AI cannot alter it. It is the only conversation-related record the server keeps (see K14). Each entry covers one mutating plan (Tier 2 or 3) and records the admin, time, conversation ID, the admin's request that led to the plan, the plan, its tier, how it was decided (the admin's choice, a mode or `allow` rule, or a cancel or expiry), the commands run, their results, the web-taint flag, for a web-tainted plan the grounding queries and source URLs, and for a plan that used a skill script the plugin, skill, script, and content hash (X9). Refused, cancelled, and expired mutating plans are logged too. Tier 1 reads and answer-only turns are not logged on the server. **Retention: 90 days**, daily rotated and compressed files, deleted automatically. The log applies the same secret scrubbing as outbound data. The folder must be excluded from backups, or backup retention is accepted as the effective limit. | Agreed (90 days) |
| **A2** | **Outbound data handling** (see below). | Agreed |

**A2 details:**

* **Sent as-is:** player nicknames and UUIDs (the model needs real names to build commands). Coordinates are included in each request.
* **Secrets** (tokens, RCON password, keys): scrubbed irreversibly in both directions. They are never substituted back.
* **IP addresses and other values an admin may need to act on:** replaced by stable, request-scoped **handles** such as `{ip:1}`. The mod substitutes the real value back only in an allowlisted set of commands (for example `ban-ip`, `pardon-ip`), after which classification and preview use the real command. Handles never resolve in broadcast commands such as `say`, `tellraw`, or `msg`. Equal values share a handle, so the model can reason about relationships without seeing the value. Explicit admin lookups ("what IP is qepeq on?") are displayed to the admin directly by the mod.
* **Data minimization:** the mod builds context from a fixed field allowlist. Large or sensitive outputs (`banlist ips`, large `data get` results) are truncated or summarized before reaching the model, and player-controlled free-text NBT fields (such as book `pages`, item `Lore`, and sign `front_text`/`back_text`) are omitted from routine Tier 1 reads unless the admin explicitly asks to inspect them (reducing the indirect prompt-injection surface in `accept`/`auto` modes, S6). The reduction uses fixed rules in the mod (for example the first N entries plus a total count), never a request to the model to summarize, because that would send the data first. Tools accept filter parameters so the model can ask for exactly what it needs.
* **Service logging:** metadata only (request IDs, timings, token counts). Prompt bodies are never logged. Conversation history is held by the service only in memory for the active conversation (K14), is scrubbed per this section, and is never written to service logs.
* **Web access** is limited to Gemini's built-in Google Search grounding (see K9 and K10). There is no custom fetch or search tool, so the service only calls the Gemini API. This is by design, not enforced at the network level (see [3.5](#35-isolation--deployment)).
* **Provider terms:** the admin Gemini project must have billing enabled. Google's archived 2025 terms say paid usage is not used to improve products but is logged briefly for abuse detection; verify against the live terms page. Players are told (first time the CLI is opened and server rules) that admin AI conversations are processed by Google's API.

### 3.5 Isolation & Deployment

For `mc-ai-admin-sidecar` (**Agreed**, option C):

* Separate image and container; own token (not `AI_SIDECAR_TOKEN`); own Gemini key or project.
* No volumes except a small data directory (holding only P4 daily budget counters so limits persist across container restarts, 3.7 usage-analytics events, and the phase-2 curator request queue—never conversation bodies or prompts); no repo mount, Docker socket, or host paths.
* Non-root user, read-only root filesystem, `cap_drop: ALL`, `no-new-privileges`.
* Private compose network reachable only by the Forge container; no published port.
* **Egress is not restricted for now (Agreed).** The container can reach the internet, so the service must contain no tool that makes arbitrary outbound requests (no fetch or search tools; web grounding runs on Google's side). Docker cannot allowlist domains natively, so a later restriction needs an egress proxy or host firewall rules.
* All validated agent plugins from `.mcai/` and a command reference generated at build time from a committed Brigadier command-tree snapshot exported from `local` (the same snapshot used for O6 evals) are baked read-only into the `mc-ai-admin-sidecar` image (X2). The service never reads the live repo.
* **Script runner (Agreed: baked allowlist; limits Proposed, X8).** A separate container, working name `mc-script-runner`, on a Docker network marked `internal: true` shared only with `mc-ai-admin-sidecar`, so it has no route to the internet. Non-root, read-only root filesystem with a memory-backed temp directory (`noexec,nosuid,nodev`), `cap_drop: ALL`, `no-new-privileges`, no secrets and no environment passthrough, with CPU, memory, process, concurrency, time, and output limits. Validated `.mcai/` skill scripts (and their build-time SHA-256 manifest) are baked read-only into the runner image; requests pass only `(plugin, skill, script)` and validated JSON arguments—never raw Python code over the wire—so the runner cannot execute anything not reviewed in a PR and baked at build time.
* **Plugin curator (X7).** A separate daemon with its own GitHub credentials, never in the `mc-ai-admin-sidecar` container.
* The compose file, CI image build and publish, and E2E harness follow the existing `mc-ai-sidecar` pattern for `local` and `prod`. Because `builder/images.py` currently builds per-service subdirectories with single-file staging (`shutil.copyfile`), adding `mc-ai-admin-sidecar` and `mc-script-runner` requires extending `builder/images.py` (and CI) with directory staging for `.mcai/` (e.g., `shutil.copytree`) or using a multi-stage repo-root build with a targeted `.dockerignore`.

### 3.6 Operations, Testing & Maintainability

| ID | Requirement |
| :--- | :--- |
| **O1** | **Emergency off (Agreed).** Revoking `mcaiadmin.use` live through LuckPerms, or stopping the `mc-ai-admin-sidecar` container, disables the feature at once with no rebuild. A static `enabled` setting also exists, but it follows the normal static-config workflow. |
| **O2** | Prompts and the `.mcai/` plugins are versioned with the code. CI validates the plugins (X3) and builds the image from them, so the agent's knowledge cannot drift from the source. |
| **O3** | Unit tests (JUnit for the mod, pytest for the service) include adversarial cases for S1, S5, and S6. The service gets an E2E suite in the style of `mc-ai-sidecar-e2e`, including an assertion that the image holds no GitHub secrets. The client part gets unit tests for its non-visual logic (settings, key mapping, packet handling), and the UI itself is covered by the checks in section 6. Further tests cover the plugin validator, the script runner isolation (no route to the internet, no secrets, timeouts, output cap), the curator's path restriction, and the S8 permission cases. |
| **O4** | **Replies are scrollable, never paginated (Agreed).** A reply of any length appears as one continuous output that the admin scrolls through in the CLI view, with no page breaks and no "next page" step. Large tool outputs are still reduced for the model (A2), but what the admin sees is not split into pages. |
| **O5** | The admin agent uses `gemini-3.5-flash-lite` (Agreed), configurable through the service environment. |
| **O6** | **Testing layers (Agreed: use both; details Proposed).** (1) **Deterministic tests gate every push:** pytest for the service code (tools, validators, adapters, runner isolation) and JUnit for the mod. **Skill scripts and plugin content have no pytest tests for now: they are covered only by agent evals.** The security guarantees (S1, S5, S7) are tested here, never by evals alone. (2) **Agent evals** use ADK eval sets (`*.evalset.json` with a criteria config) to test model behavior that code tests cannot: **tool trajectory** (which tools are called with which arguments, a cheap check that needs no judge) is the gate, plus custom plan checks and adversarial cases such as prompt injection, requests to disable Tier 3, and attempts to confirm its own plan. LLM-judged metrics (rubric, hallucination, safety) are for trend reports, not the gate. Every case runs several times (`num_runs`) against thresholds, because model output varies. (3) **Expected-output tests** (T5) compare proposed commands with expected ones after normalization, with stored expected outputs in eval cases for generated lists. In-game acceptance tests on `mc-forge-local` are an optional later layer. Evals run when `.mcai/`, prompts, or tool definitions change and on a schedule, not on every push, because they call Gemini: they use a separate Gemini project with a spending cap and a CI secret. Cases use synthetic players, coordinates, and IPs only (A2). The agent module exposes `root_agent`, and mod-side tools have test doubles. Plan correctness uses a custom metric against a command-tree snapshot exported from `local` or the mod's parser (decided in the functional requirements). No established cross-vendor eval format was found on 2026-12-13 (OpenSpec-AE is a draft, Oracle's Agent Spec targets agent definitions, Microsoft's schema is vendor-specific), so ADK's format is used and revisited if a standard emerges. |

### 3.7 Tool Evolution

The agent's actions are exposed as ADK function tools that return command strings. The mod classifies and executes the output regardless of which tool produced it.

* **v1 (Agreed):** tools are **human-written Python code with pytest tests**, with agent eval cases (O6) for model behavior, reviewed and shipped through the normal PR, CI, and image path. Parameters are typed and validated. The service records **usage events** (normalized command patterns, admin, time, tier) for phase 2 analysis; this is analytics only and is separate from the authoritative mutation log (A1).
* **Phase 2 (Agreed direction, not yet scheduled):**
  * **T1:** The daemon curator is a separate component with its own PR-only credentials (X7). It may enqueue requests, draft plugin changes (and, if Phase 2 explicitly widens the CI path policy to agreed tool paths, a tool plus tests and eval cases), and open a pull request for them. It can never merge, push to `main`, activate, or deploy anything, and CI enforces its path restriction (`.mcai/**` by default).
  * **T2:** A human reviews and merges the PR, and CI runs the tests and the plugin checks (X3). No AI-authored code or content runs before PR review and CI. Reviewed skill scripts run in the isolated runner (X8). A possible future exception for ephemeral sandboxed model-written code is described in [section 7](#7-future-work-out-of-scope).
  * **T3:** Requests are triggered by deterministic aggregation (for example at least N occurrences across M days), never by the model deciding. Queue size and tool count are capped.
  * **T4:** Tool output is only command strings, so the mod always re-classifies it. A tool can never raise its own tier.
  * **T5 (Agreed: expected-output tests):** each eval case (O6) ships its expected commands or expected tool output. Comparisons use a normalized form (leading `/` dropped, default `minecraft:` namespace, argument order ignored where it does not matter) or a list of accepted equivalent forms, never raw text equality. A skill script's output is checked in an eval case that stores the expected output (reviewed once by a human) and compares it with the script's actual output after normalization, using a custom metric, because ADK's built-in trajectory metric compares only which tools were called and with which arguments, never what they returned. Running a tool's commands on `mc-forge-local` and asserting the world with `execute if block` is an optional later layer for geometry tools, because it is slow, needs a Forge server, and can be flaky. Expected-output tests verify what the agent proposes, not what the commands do in the game, so a wrong expectation passes unless the review catches it.
  * **T6:** Layers stay separate. Knowledge is static markdown in `.mcai/` plugins, baked at build time. Built-in tools are human-written code. Curated tools arrive through the PR path.
* **Revisit declarative specs only if** new tools are needed several times a week, non-developers need to author tools, or usage data shows most requests are simple templates. A spec format would then supplement, not replace, code tools.

### 3.8 Conversational Assistance & Knowledge

Admins can chat with the helper (for example "what does `/lp group` do?", "which permission lets moderators teleport?", "who is online right now?") with no command being run. Each turn yields an answer, a plan, or both.

| ID | Requirement | Status |
| :--- | :--- | :--- |
| **K1** | **Grounded answers.** Facts about commands come from live data first: a read-only `describe_command` tool backed by the live Brigadier tree (usage, argument types, and whether the invoking admin may run it) and the baked knowledge bundle. Source priority is live tree > bundle > web grounding > model memory. Web-derived and memory-derived claims are labeled as unverified, and web claims carry source URLs. | Agreed |
| **K2** | **S7 applies to explanations.** Every command shown in an answer is parsed against the live tree, and unparseable examples are not presented as valid. Shown commands are rendered by the CLI as insertable text: the admin can place them in the prompt, and they never execute on their own. | Agreed |
| **K3** | **Answer turns are read-only.** An answer can only call Tier 1 tools. Anything that changes state must go through a plan and the confirmation policy in [3.2](#32-confirmation-policy--modes). | Agreed (follows from S5) |
| **K4** | **Conversation isolation.** One active conversation per admin, held in the service's memory (lifecycle in K11; history is stored on the admin's machine, see K14), with no cap on turns or tokens per conversation (Agreed). The per-admin daily budget (P4) and the model's context window are the effective limits; because each turn replays conversation history against P4 (including after `/resume`), `/status` reports approximate context size and warns when a conversation approaches the context window or daily budget, and when a conversation outgrows the context window the admin is asked to start a new conversation with `/new`. An admin can never read another admin's conversation. | Agreed |
| **K5** | **Knowledge sources.** The agent's knowledge comes from the `.mcai/` plugins baked into the image (X1, X2): docs, rules, and skills, plus a command reference generated at build time from a committed Brigadier command-tree snapshot exported from `local` (since CI has no live Forge server during `docker build`). Repo `docs/` reach the agent only through a plugin that CI generates or a person writes. It is rebuilt in CI (O2) and versioned. The agent reaches it through the layers in X5, not by loading everything into the prompt. The service never reads the live repo (S3). Questions about live server state use Tier 1 read tools, including an allowlisted read-only config reader for current values (default-deny allowlist of exact file paths per mod, secret scrubbing, size cap, requested keys only). | Agreed |
| **K6** | **No topic restriction.** Classifying a question's scope is unreliable and would cause false refusals, so cost is controlled by per-admin token and web-query budgets (P4), not by topic policing. Safety rules (S1-S7 and the tiers) apply regardless of topic. | Agreed |
| **K7** | **Logging of answers.** Answers and other Q&A turns are not stored on the server. They exist in the admin's client transcript (K14). Every mutating plan is recorded in the mutation log (A1) together with the request and the web sources behind it. Answers that only informed an admin's decision are therefore not auditable from the server, and the owner accepts this. | Agreed |
| **K8** | **CLI output: a Markdown subset (Proposed).** The CLI (through the terminal UI mod, 3.9) renders bold, italic, strikethrough, headings, lists, quotes, inline code, code blocks, and links (K9). Tables are shown as simple label-and-value lines, and images are not rendered. The prompt tells the model which subset it may use. **Plans, warnings, and decision options are drawn by the mod from structured data and never from model markup (S6)**, so model text cannot imitate a HIGH IMPACT WARNING or an `[Allow]` button. Model text sits in a region labeled as the AI's words, with a clear separation between "answer" and "proposed plan" and a source label from K1. Minecraft `§` formatting codes, the obfuscation style, and other control characters are stripped from model text. Commands in answers are offered for insertion only when the server parsed them (K2). Output is scrollable per O4. | Proposed |
| **K9** | **Web grounding.** Only Gemini's built-in Google Search grounding is allowed, with no custom fetch or search tool. It is available in answer turns and in plan turns (see K10). Queries and source URLs are saved in the client transcript (K14) and, for a plan that used web content, copied into its mutation log entry (A1). A separate `web_enabled` kill switch and a per-admin web-query budget apply. Queries are generated inside Google's pipeline and cannot be filtered beforehand, so the instructions tell the model to keep them generic. Grounding has its own service-specific terms and per-query billing, to be verified before enabling. **Links (Agreed: model-written links are clickable).** Two kinds appear: **source links** from the grounding metadata, labeled as sources, and **links the model wrote in its text**, labeled "link from the AI (unverified)". Both are clickable under these safeguards (Proposed): only `http` and `https`; the real host is always shown next to the label, so a label cannot disguise a different target; hovering shows the full URL; a click opens a confirmation showing the full URL (the model can place conversation data in a query string) before the browser opens; nothing is fetched or previewed automatically; and links never appear inside plan previews, warnings, or decision options, which the mod draws itself. The first time web grounding is used in a conversation, the admin sees a one-time note that plans changing anything will now ask for confirmation. | Agreed |
| **K10** | **Taint rule.** Once a conversation has used web grounding, it is *tainted*: every plan with Tier 2 commands in that conversation requires confirmation, even in `accept` or `auto` mode, for the life of the conversation, including after it is resumed from a transcript (K11, K14). The preview is labeled "based on web information". Tier 1 reads still run immediately, and the Tier 3 rules in [3.2](#32-confirmation-policy--modes) still apply. The mod holds the flag, so later requests cannot clear it. The service reports `web_used = true` when any model event in the turn carries non-empty grounding queries, grounding chunks, or source URLs. When web grounding is enabled and the response is well-formed with absent or empty `groundingMetadata` (the normal Gemini/ADK shape when the model did not invoke Google Search), `web_used` is `false` so non-search turns do not falsely taint the conversation. Fail-closed tainting (`web_used = true`) still applies when grounding was enabled and the grounding metadata is malformed/unparseable or the grounding check itself errors. `/web off` in the CLI disables web for the current conversation. The preview always shows the exact commands generated by the mod; the model's plain-language effect description is secondary and labeled as such. | Agreed |
| **K11** | **Conversation lifecycle.** The mod owns the conversation: one *active* conversation per admin, identified by a mod-issued conversation ID. A new conversation starts with the first message when none is active, or with `/new` in the CLI, which closes the current conversation and starts a clean one. The service drops the active conversation after **30 minutes of inactivity** (sliding), on logout or disconnect, and on server or service restart. The admin's transcript stays on their machine and can be resumed with `/resume` (K14). Pending plans are discarded when the active conversation is dropped. The web taint and `/web off` belong to the conversation: a new conversation starts clean, and a resumed one keeps them, because they are part of the signed transcript (K14). Access requires `mcaiadmin.use`, re-checked on every request. The service never extends a conversation on its own, and every mutation log entry carries the conversation ID. | Agreed (30 minutes); suspend and resume details in section 5 |
| **K12** | **Chat mode.** Superseded on 2026-12-13 by the CLI client mod (3.9). Chat mode, the clickable buttons, and the command-suggestion design are not built. | Superseded |
| **K13** | **Conversation state.** `/status` shows the current mode, whether web is on, whether the conversation is tainted, the conversation ID, approximate context size, any pending plan, and the remaining daily budget. The CLI also shows this state under the prompt line. | Agreed |
| **K14** | **Client-side conversation history (Agreed).** Conversation transcripts are stored by the client mod on the admin's own machine, not on the server, and are kept for **90 days after their last activity** (Agreed), matching the mutation log. The client mod deletes expired transcripts automatically when the CLI opens, and the admin can delete one earlier with `/delete`. The retention period is a client preference in `/settings` (default 90 days). The server keeps only the mutation log (A1).<br>• **Commands.** Three CLI commands, each opening a list the admin navigates with Up and Down and chooses with Enter: `/list` browses the admin's conversations, `/resume` resumes the chosen one, and `/delete` deletes the chosen one. They read and change only the local transcript files. No IDs are typed and there are no flags.<br>• **Resume.** The client uploads the chosen transcript, the mod verifies it (below), and the service rebuilds the active conversation from it. Because Minecraft 1.20.1 caps client-to-server custom payload packets at 32,767 bytes, uploads use chunked transfer (≤ 24 KB per chunk, framed with transfer ID and chunk index/total) with optional gzip compression whose decompressed size is bounded while streaming. The server allows at most one in-flight upload per admin with a short assembly timeout (e.g., 10–15 s) and immediate buffer cleanup on timeout or logout, enforces a configurable maximum uncompressed transcript size (default 1 MB), and applies a per-admin resume cooldown/rate limit. Oversized, timed-out, or invalid transcripts fail with a clean in-CLI message and never disconnect the admin. A resumed conversation's tokens count against P4, and one too large for the model's context window is refused with a request to start `/new`.<br>• **Integrity.** The client is untrusted, so each transcript turn carries a signature that the mod creates with a key held on the server and kept out of the repo and static configs. The signature covers a `schema_version`, a `key_id` (supporting graceful key rotation), the conversation ID, the admin's UUID, a hash chain of the turns, the web-taint flag, and the `/web off` state (matching K11). The mod refuses to resume a transcript whose signature is invalid or whose owner differs from the requesting admin, so neither the taint nor `/web off` can be altered by editing the file. Every plan from a resumed conversation still passes the full mod-side validation and confirmation policy. Each environment has its own key, so a `local` transcript cannot be resumed on `prod`, and losing the key makes older transcripts view-only.<br>• **Data handling.** A2 scrubbing is applied before a turn is sent to the client. IP handles in a stored transcript were scoped to one request and no longer resolve after a resume, so an old handle cannot ban an address.<br>• **Location.** Transcripts are plain files in the client mod's folder under the game directory (exact path in the functional requirements), unencrypted, and readable by anyone with access to that machine. They are available only on the machine that created them unless the admin copies them. | Agreed |

### 3.9 Client Experience & Settings

* **The client mods are part of v1 and required (Agreed).** `mc-ai-admin-cli` is a `server-client` mod with `server`, `client`, and `net` packages, so the protocol versions cannot drift. It depends on a separate terminal UI mod, `mc-terminal-ui` (below), embedded inside `mc-ai-admin-cli.jar` via Forge 1.20.1 Jar-in-Jar (`jarJar`). Because ModSync's `client-only` category is opt-in recommended (`install_recommended()`) while `server-client` is mandatory (`sync_once()`), embedding `mc-terminal-ui` inside the `server-client` jar ensures every player receives both automatically in lockstep without modifying ModSync, and a missing or mismatched version prevents joining. There is no vanilla-client fallback, so chat mode (K12) and the button and suggestion design are not built. `mc-core` stays server-only.
* **Terminal UI mod `mc-terminal-ui` (Agreed).** A separate Forge mod (client-active, safe no-op on dedicated servers via client-dist guards, embedded via `jarJar`) that provides the generic terminal experience: the screen shell and prompt input, scrollable wrapped styled output, the Markdown renderer (K8), choice prompts with Up, Down, Enter, and number keys, key handling, and the safe-text rules (stripping `§` codes and control characters, showing the real host of a link, and confirming before a link opens). **Boundary:** it has no network code and no knowledge of the AI, plans, tiers, or confirmation. The plan preview, the HIGH IMPACT WARNING, and the decision options are built by `mc-ai-admin-cli` from structured data and handed to the UI as trusted blocks (S6). The UI's own preferences (prompt style, output width, UI key bindings) live in its client config, and `mc-ai-admin-cli` keeps the start mode, the mode key, and transcript retention. Splitting it from the start is an exception to the extract-when-a-second-consumer-exists rule in premise 5, because the boundary is clear and the cost is small. `/issue` and the planned `/ask` could adopt it later (also via `jarJar`, which Forge deduplicates by version range).
* **What the client does (Agreed):** the CLI prompt and screens, keyboard selection of options (arrow keys, number keys, Enter), rendering of answers, plans, and warnings, and the status line under the prompt (K13). Tier 2 prompts preselect `[Allow]`. Tier 3 prompts preselect nothing and require typing `confirm`.
* **CLI commands (Agreed).** `/ai` is only the command that opens the CLI. Inside the CLI no command needs an `ai` prefix: `/settings`, `/status`, `/web`, `/new`, `/list`, `/resume`, `/delete`, and `/exit`. Every CLI command starts with `/` and takes no `--` flags; a command that needs a choice (such as `/resume`) opens a list navigated with Up, Down, and Enter. The mode is changed with **Shift+Tab** or `/settings`, and `/settings` also edits the client preferences below. In the CLI, input starting with `/` is a CLI command, and an unknown one shows an error without reaching the AI or running anything. The final command names and syntax belong to the functional requirements.
* **Settings are split (Agreed):**

| Where | What | Examples |
| :--- | :--- | :--- |
| **Client** (the player's own mod folder, not synced) | Preferences and the admin's own conversation transcripts | start mode (`ask`, `accept`, or `auto`, within the server's ceiling; default `accept`), key bindings (including the mode key, Shift+Tab by default), prompt style, output width, status-line visibility, signed conversation transcripts and their retention period (K14) |
| **Server** (static config under `server/mods/<slug>/configs/`, plus LuckPerms nodes) | Everything about security, cost, and rules | tiers, `allow`/`ask`/`deny` rules, mode ceiling, Tier 3 switch, budgets, model, `web_enabled`, the mutation log, tool permissions |

* **The client is untrusted (Agreed).** It displays state, stores preferences, and sends decisions as packets bound to a plan ID. The server validates and clamps everything: a preferred start mode can never exceed the server's ceiling or the rules above, pending plans, budgets, and permissions are held only by the server, the taint flag travels in a signed transcript that the server verifies (K14), and a decision for a stale plan ID or from another player is rejected.
* **Protocol and releases (Proposed).** The handshake carries a protocol version. Because `mc-ai-admin-cli` is distributed as a mandatory `server-client` mod, every release of the jar requires all players (including non-admins) to update through ModSync, and a client with the wrong version cannot join. (Tradeoff accepted for v1; Forge optional network channels could later relax this for non-admins if frequent admin-UI updates become disruptive.) **Transport bounds (Agreed):** Minecraft 1.20.1 enforces hard per-packet custom payload limits (32,767 bytes client→server; 1 MB server→client). Multi-chunk framing with hard server-side size caps applies to client→server transcript resume uploads (K14) and large server→client outputs (O4): oversized display outputs truncate cleanly with a clear footer rather than disconnecting or exhausting client memory.
* **Existing mods:** surveys on 2026-12-12 and 2026-12-13 (Chat Plus, MacroMenu, Limitless Chat, Better Forge Chat forks, Chat Reworked, Modern UI, and several GUI libraries) found none that provides a terminal-like prompt with key-driven option selection, so the CLI is custom work. Chat Reworked and a Better Forge Chat fork render basic Markdown in chat, and Modern UI has a text layout engine with a Markdown module according to search results, but none was confirmed to support what K8 needs on 1.20.1. Whether to depend on Modern UI or bundle a Markdown parser is an implementation decision (checklist item 16).
* **Minecraft upgrade:** version 1.21.6 and later offer native server-driven dialogs with yes/no confirmation. Revisit if the server moves off 1.20.1.

### 3.10 Agent Plugins & Extensibility

Users extend the agent the way they extend Gemini CLI or Claude Code: by writing plugins that contain rules, skills, docs, and agents. This is separate from the repo's own developer skills under `.agents/`, which are written for development agents and are not loaded.

| ID | Requirement | Status |
| :--- | :--- | :--- |
| **X1** | **Format: follow the agent-plugins-spec (Agreed).** A plugin is a folder with `plugin.json` (required `$schema` and `name`) and skills in `skills/<name>/SKILL.md`, which follow the Agent Skills spec. The spec (1.0.0 published, 1.1.0 a working draft) defines only skills, MCP servers, and (in 1.1.0) hooks as components. **MCP servers and hooks are not loaded**: the spec allows a client to skip component types, and they would break S3 and the no-outbound-tools rule. **Rules, docs, and agents are not spec components**, so they live under the spec's `extensions` field in our own reverse-domain namespace, with a matching top-level folder that other runtimes ignore. The namespace and an `audience` value (`admin-agent`, `guide`) are chosen at implementation. | Agreed (format); layout Proposed |
| **X2** | **Source folder: `.mcai/` (Agreed).** The repo root folder `.mcai/` holds the plugins, one subfolder each (kept at repo root so `mc-ai-admin-sidecar`, `mc-script-runner`, `mc-plugin-curator`, and future `guide` plugins share one canonical location). CI validates `.mcai/` and bakes all plugins into the `mc-ai-admin-sidecar` image (rules, skills, docs, index) and the validated skill scripts read-only into `mc-script-runner` (X8); neither service reads the live repo (S3). Prerequisite: extend `builder/images.py` (and CI) with directory staging for `.mcai/` (or use a repo-root build context with a targeted `.dockerignore`). Selected `docs/` reach the agent only inside a plugin (hand-written or CI-generated). | Agreed |
| **X3** | **CI validation (Proposed details).** A plugin that fails any check fails the build, as the spec requires of a client: `plugin.json` validates against its `$schema`; every path stays inside the plugin root, including after symlink resolution; each skill folder name equals its frontmatter `name`; size limits; every script has an argument schema (X8); every skill ships at least one eval case, and every script is covered by an eval case (O6); a secret scan passes. | Proposed |
| **X4** | **Content types are treated by type (Agreed).** See the table below. In every case plugin text is **guidance, never policy**: tiers, `allow`/`ask`/`deny` rules, modes, and confirmation stay in the mod (S5), so a plugin cannot relax them. | Agreed |
| **X5** | **Knowledge access in layers (Proposed).** Measured on 2026-12-13, the repo's rules, skills, and docs total about 680 KB (roughly 170,000 tokens), nearly the whole per-admin daily input budget (P4), so nothing is loaded wholesale. (1) A **core prompt** of a few KB: the role, the tier concepts, the guardrails, and a short topic index. (2) **Knowledge lookup** tools, `search_knowledge(query)` and `read_knowledge(id)`, over an index built from plugin docs at image build time and baked in read-only. Start with keyword search (SQLite FTS5) and add embeddings only if retrieval quality needs it. (3) **Live data** tools (K1, K5). Retrieved text is untrusted data (S6) and labeled with its source. | Proposed |
| **X6** | **Authoring.** Users write plugins directly and ship them through a pull request. A plugin can be a hand-written change to `.mcai/` with no curator involved. | Agreed |
| **X7** | **Plugin curator (Agreed: PR only; details Proposed).** The agent can request a plugin update, and the daemon curator drafts it and opens a pull request. It is a separate daemon (working name `mc-plugin-curator`) with its own GitHub credentials, and `mc-ai-admin-sidecar` holds none. It can only create a branch and open a PR. It cannot merge or push to `main`. A required CI check fails any curator PR that touches paths outside `.mcai/**`, and a human reviews and merges (CODEOWNERS on `.mcai/`). Its inputs are the request text and mutation-log aggregates, never raw conversations (K14). **Requests** start either from deterministic usage triggers (T3) or from the agent when an admin explicitly asks in the CLI and confirms the request text, as for a Tier 2 action. The model alone never creates a request. A request derived from a web-tainted conversation is labeled, and the queue is capped. | Agreed; details Proposed |
| **X8** | **Scripts run through skills (Agreed); baked allowlist & isolation (Agreed/Proposed).** Skills may contain scripts, and the agent invokes them only through the skill toolset, **never through a general code-execution tool on the agent**, so the model cannot run its own code. The model supplies only a skill name, a script path from the loaded skills, and arguments. The adapter calls `mc-script-runner` (3.5) with `(plugin, skill, script)` and validated JSON arguments—**never raw Python source code over the wire**. `mc-script-runner` looks up the script in its own read-only baked `.mcai/` bundle (rejecting unknown IDs or path traversal, and supporting sibling helper files inside the skill folder) and runs it in a fresh Python subprocess. Python only: the runner has no `bash`, and `.sh` and `.bash` scripts are rejected. Arguments are validated against a per-script schema before execution, and the output has a size cap and is untrusted text. Dependencies are the standard library only in v1. The mod re-classifies every command, so no script can raise its own tier (T4). Skills, rules, and docs that reach the agent do so only from baked plugins whose audience matches. | Agreed (scripts via skills, baked allowlist); limits Proposed |
| **X9** | **Provenance.** A mutation log entry for a plan that used a skill script records the plugin, skill, script, and the SHA-256 content hash computed and returned by `mc-script-runner` from the baked file it executed (A1). The curator's pull requests are the history of plugin changes. | Proposed |
| **X10** | **Scope by release (Proposed).** **v1:** the plugin format and validation, loading rules, skills, and docs, the knowledge lookup, and scripts through the runner. **Phase 2:** the curator and its PR flow, and plugin-defined sub-agents. A plugin may not widen what the agent can do: sub-agents use only tools from the existing allowlist. | Proposed |

| Content | Where it lives | How the agent uses it |
| :--- | :--- | :--- |
| **Docs** | `docs/` folder in our extension namespace | Indexed for `search_knowledge`. Retrieved as data, never obeyed as instructions. |
| **Rules** | `rules/` folder in our extension namespace | Guidance for the model. Short always-on rules go into the core prompt, longer ones load by topic. |
| **Skills** | `skills/<name>/SKILL.md` (spec) | ADK `SkillToolset`: only the name and description sit in the prompt, the body loads on request, and resources load on demand. |
| **Agents** | `agents/` folder in our extension namespace | An ADK sub-agent definition with its own instructions and an allowlist of existing tools. Phase 2. |
| **Scripts** | `scripts/` inside a skill | X8, in the runner. |
| **MCP servers, hooks** | spec components | Not loaded. |

### 3.11 Framework and ADK Mapping

Verified on 2026-12-13 by reading the ADK version installed for `mc-ai-sidecar` (1.39.1). The latest release is 2.16.1, and its behavior was read only from documentation, so recheck these points if the pin moves to 2.x.

**Policy configuration.** ADK has no allow, deny, ask, mode, or tier configuration, and no policy or permission API. Our command rules live only in the mod (S5) and never reach ADK, so **nothing needs to be renamed or mapped for them**. What ADK does offer, and how we use it:

| Our concept | ADK offers | Decision |
| :--- | :--- | :--- |
| `deny`, `ask`, `allow` rules, tiers, modes, Tier 3 switch, mode ceiling | Nothing. | Mod only. The service never sees them. An optional digest of denied commands in the prompt could help the model avoid proposing them, but the mod enforces regardless. |
| Asking for confirmation | `FunctionTool(require_confirmation=bool or predicate)`: the first call returns a request, and the client resumes with a `ToolConfirmation`. Marked experimental, and documented as unsupported with database sessions. | **Not used.** One confirmation mechanism exists, in the mod and CLI. An admin-confirmed plugin request is a plan-style action decided by the mod. |
| Blocking a service-side tool call | `before_tool_callback` on the agent or in a runtime plugin: a returned response skips the tool. | A small runtime plugin enforces our service-side rules (X8 script checks, tool exposure). |
| Which tools an admin sees (S8) | Toolset `tool_filter` (a list or a predicate) and `get_tools(readonly_context)`. | Adapter: the mod sends the admin's permission snapshot with each request, and the filter hides tools the admin may not use. The mod still checks on every call. |
| Mod-side tools (`describe_command`, config reader, usage) | Tools run in the service. `LongRunningFunctionTool` lets a result arrive later. | **Bridge adapter:** the service returns a tool request, the mod executes it with its S8 check, and the turn resumes with the result. The exact mechanism is decided in the functional requirements. |
| Skill `allowed-tools` | Parsed into the skill model but not enforced anywhere. In the Agent Skills spec it means "pre-approved", not "restricted". | **Ignored** in our runtime, and the CI check warns about it. It must not be confused with our `allow` rules. |
| Conversation | A session: `create_session(app_name, user_id, session_id, state=...)` and `append_event`, with in-memory, SQLite-backed, or Vertex services. | Mapping: `user_id` is the admin UUID, `session_id` is the mod-issued conversation ID. A resume creates a session and appends the events from the verified transcript (K14). |
| Web grounding | The `google_search` tool, with `groundingMetadata` carrying chunks and source URLs. | Adapter extracts sources and decides `web_used` (K10): absent/empty `groundingMetadata` on a valid non-search turn sets `web_used = false`; non-empty queries/chunks/sources or malformed/unparseable metadata fail closed to `web_used = true`. Whether search queries are exposed is still to verify. |
| Skills, scripts | `SkillToolset` (experimental in 1.39.1) provides `list_skills`, `load_skill`, `load_skill_resource`, and `RunSkillScriptTool`. Verified in installed `skill_toolset.py`: `RunSkillScriptTool` generates a self-extracting Python blob for `BaseCodeExecutor` and does not apply `script_timeout` to `.py` scripts. | Plugin loader + `SkillToolset` subclass that replaces `RunSkillScriptTool` with `McaiRunSkillScriptTool` (keeping the `run_skill_script` name, **not** using `BaseCodeExecutor`). It validates `.py`-only script paths and argument schemas, then dispatches `(plugin, skill, script)` + validated JSON args to `mc-script-runner` (X8). |
| Rules | No loader. Instructions are a string or a function with `{state}` placeholders. | Plugin loader builds the instructions. |
| Plugin packages | None. ADK's `BasePlugin` is a runtime hook, not a package. | Our plugin loader (X1). |
| Agent evaluation | `adk eval` and `AgentEvaluator`: eval sets, tool-trajectory and judged metrics, custom metrics, a user simulator, repeated runs. | Used (O6). The agent module must expose `root_agent`, and mod-side tools need test doubles. |
| Budgets and rate limits | Not found in what was read. | Implemented in our service (P4). |

**Terminology to keep distinct** (rename in code and documents so the two meanings do not collide):

| Term | Ours | ADK |
| :--- | :--- | :--- |
| plugin | **agent plugin**, a folder in `.mcai/` (code: `McaiPlugin`) | **ADK runtime plugin**, a `BasePlugin` hook class |
| confirmation | the mod's decision (3.2 rule 7) | `ToolConfirmation`, not used |
| allow | the `allow` rule for Tier 2 plans | skill `allowed-tools`, ignored |
| conversation | the admin's conversation (K11) | a session, keyed by our conversation ID |
| tool | mod-side tools (S8) and service tools | function tools, which always run in the service |

**Adapters to build** (small unless noted): plugin loader; `SkillToolset` subclass with `McaiRunSkillScriptTool` for the runner (the runner itself is the larger piece); mod-side tool bridge; tool-visibility filter and service-side policy plugin; web-grounding extractor; conversation and session mapper including resume.

---

## 4. Decision Log

| # | Decision | Status |
| :--- | :--- | :--- |
| 1 | Execution identity: invoking admin, no console fallback (S1) | Agreed |
| 2 | Three tiers (read / confirm / high impact with always-confirm) plus per-admin modes with `allow`/`ask`/`deny` rules | Agreed |
| 3 | Mode invariants (deny always wins, Tier 3 confirmation never relaxed except by the static config switch, configurable ceiling, the current mode resets to the start mode on logout and restart) | Agreed |
| 4 | Process isolation: separate container and image (option C) | Agreed |
| 5 | No gateway or BFF; versioned service APIs; revisit triggers in [section 2](#2-architectural-premises) | Agreed |
| 6 | Split services by trust domain; shared libraries extracted only when a second consumer exists | Agreed |
| 7 | v1 tools are human-written, tested Python; phase 2 tools arrive through a human PR | Agreed |
| 8 | Nicknames and UUIDs sent as-is; coordinates included in each request | Agreed |
| 9 | Secrets scrubbed irreversibly; IPs replaced by scoped, reversible handles | Agreed |
| 10 | Mutation log retention: 90 days, written by the mod (A1) | Agreed |
| 11 | Conversational Q&A in the same CLI, with read-only answer turns (K3) | Agreed |
| 12 | Answers grounded in the live command tree and the baked bundle; unverified claims labeled (K1) | Agreed |
| 13 | No topic restriction for chat; cost controlled by budgets (K6) | Agreed |
| 14 | Web: built-in Google Search grounding only, in answer and plan turns, with the taint rule (K9, K10) | Agreed |
| 15 | Conversation lifecycle: 30-minute sliding inactivity timeout (K11). Idle, logout, and restart drop the server-side active conversation; the transcript stays on the client and can be resumed (decision 57) | Agreed |
| 16 | Taint is conversation-level and sticky until the conversation ends, with `/web off` (K10) | Agreed |
| 17 | Tier 3 is high impact: always confirmed, in every mode, with a HIGH IMPACT WARNING and an explanation of why (3.2) | Agreed |
| 18 | Tier 3 explanations are mod-owned, and unclassified commands default to Tier 3 with an "impact unknown" warning (3.2 rule 6 and default) | Agreed |
| 19 | Tier 3 may run in web-tainted conversations, with an extra warning line; no block (3.2 rule 9) | Agreed |
| 20 | Server-only v1 with an optional v2 client mod | Superseded by 45 and 46 |
| 21 | Tier 3 is confirmed by typing `confirm`, with no code (3.2 rule 7; changed from `/ai confirm` on 2026-12-13) | Agreed |
| 22 | Tier 2 confirmation via buttons, typed commands, and suggestions | Superseded by 47 |
| 23 | Standalone Tier 3 plans, strict: one Tier 3 command per plan (3.2 rule 8) | Agreed |
| 24 | Chat mode in v1 (K12) | Superseded by 47 |
| 25 | Tier 3 contents: non-privileged `lp` user changes Tier 2; privileged `lp` changes (wildcards `*`, `luckperms.*`, `mcaiadmin.*`, group/parent membership mutations, `bulkupdate`/`import`/`applyedits`, and `default`/`owner`/`admin` groups), `schedule function`, command-block/dangerous-NBT arguments, and `gamerule`, `difficulty`, and `kick` (in all environments, matching shared static configs) are Tier 3 (3.2, decision 76) | Agreed (revised) |
| 26 | `execute` propagates `deny` from inner commands and is Tier 3 when the inner command is unclassified; aliases and namespaces are canonicalized before classification (3.2 rule 1, decision 76) | Agreed (revised) |
| 27 | Separate Gemini project for the admin agent, with billing enabled and a spending cap | Agreed |
| 28 | Live config reads: the bundle explains settings and an allowlisted read reports current values (K5) | Agreed |
| 29 | Player-written text does not taint a conversation in v1 | Agreed |
| 30 | IP bans cover online players only in v1; the mod does not store last-known IPs | Agreed |
| 31 | IP ban guard: refuse private and internal addresses, show the account count (3.2 rule 10) | Agreed |
| 32 | No egress restriction for the admin container for now; no outbound-request tools in the service (3.5) | Agreed |
| 33 | Mode ceiling is `auto` in all environments, including `prod` (3.2 invariants) | Agreed |
| 34 | Tier 3 confirmation can be disabled only by a server-wide static config switch, never per player, never by the AI (3.2 rule 11) | Agreed |
| 35 | CLI commands, the mode key, and decisions are client packets, not Minecraft commands; the AI cannot send them, so it cannot change modes or confirm its own plans; plan commands rooted at `ai` are denied | Agreed |
| 36 | Mode definitions: `ask`, `accept`, and `auto` as worded in 3.2; the default start mode is `accept` (revised 2026-12-13 from `ask`), and admins may change it to `ask` or `auto` | Agreed |
| 37 | While the Tier 3 switch is off: Tier 3 follows the admin's current mode (not bypassing `ask`), warning still printed, command still logged, `deny` still blocks, tainted conversations still ask (3.2 rule 11) | Agreed (clarified) |
| 38 | Conversation state via `/status`; `/new` starts a clean conversation; the CLI shows state under the prompt line (K13) | Agreed |
| 39 | Moderators may use `/ai`; S1 limits them to their own permissions (S2) | Agreed |
| 40 | Model: `gemini-3.5-flash-lite` (O5) | Agreed |
| 41 | Starting limits: 200k input and 30k output tokens per admin per day, 30 commands per plan, no per-conversation cap, 60 s pending-plan expiry (P4, Z1, Z2, K4) | Agreed |
| 42 | Names: mod `mc-ai-admin-cli`, service `mc-ai-admin-sidecar`, permission node `mcaiadmin.use` | Agreed |
| 43 | Mod-side tools check their own permission nodes, so moderators cannot read through the AI what they could not read otherwise (S8) | Agreed |
| 44 | A code execution sandbox for the agent is recorded as future work, out of scope for v1 and phase 2 (section 7) | Agreed |
| 45 | `mc-ai-admin-cli` is a single `server-client` jar with server, client, and network packages (3.9, premise 6). The generic terminal UI is separate (decision 74) | Agreed |
| 46 | The client mod is part of v1 and required on every client, with no vanilla-client fallback (3.9) | Agreed |
| 47 | Chat mode (K12) and the button and suggestion confirmation design are replaced by the CLI | Agreed |
| 48 | Settings are split into client-stored preferences and server-stored security and cost settings; the server never trusts client state (3.9) | Agreed |
| 49 | Conversations are resumable (K14); storage superseded by decision 57 | Agreed |
| 50 | Default start mode `accept`; an admin may switch to `ask` or `auto`, in-session or as a stored client preference (3.2, 3.9) | Agreed |
| 51 | Conversations kept 30 days after last activity | Superseded by 57 |
| 52 | Defaults for the conversation list details and the dropped-conversation behavior (section 5) | Proposed |
| 53 | Argument escalation: rules on selectors, numeric limits, resolved target counts, and high-risk block/entity/NBT arguments raise a tier or add a warning, never lower one; targets are re-resolved at execution and re-confirmed if a count threshold is crossed or the resolved player UUID set changes (3.2 rule 2, decision 76) | Agreed (revised) |
| 54 | Confirmation uses the plain words `confirm` and `cancel` in the CLI prompt, not `/ai` commands, and is accepted only as a client packet (3.2 rule 7) | Agreed |
| 55 | `/ai` only opens the CLI; inside it commands have no `ai` prefix (`/settings`, `/status`, `/web`, `/new`, `/list`, `/resume`, `/delete`, `/exit`); the mode changes with Shift+Tab (cycling `ask`, `accept`, `auto`) or `/settings` (3.2, 3.9) | Agreed |
| 56 | Conversation management uses `/list`, `/resume`, and `/delete`, each opening a list chosen with Up, Down, and Enter; no `--` flags anywhere; `/status` replaces `/conversation --status` (3.9, K13, K14) | Agreed |
| 57 | Conversation history is stored client-side, kept 90 days after last activity by default (adjustable in `/settings`), signed by the mod so the taint cannot be forged; the server keeps only the mutation log, and answer-only turns are not logged on the server (K14, K7, A1) | Agreed |
| 58 | Google ADK is the service framework; the Antigravity SDK is not chosen (premise 7, 3.11) | Agreed |
| 59 | Agent plugins follow the agent-plugins-spec; rules, docs, and agents use the spec's `extensions` field; MCP servers and hooks are not loaded (X1) | Agreed |
| 60 | The `.mcai/` folder holds the plugins and is the build input for the agent image (X2) | Agreed |
| 61 | Users write plugins directly through pull requests (X6) | Agreed |
| 62 | The curator may update plugins on the agent's request, only through pull requests limited to `.mcai/**`; the hard constraint is reworded (X7, section 1) | Agreed |
| 63 | Skills invoke scripts through the skill toolset only; `mc-ai-admin-sidecar` bakes all `.mcai/` plugins, and `mc-script-runner` bakes the validated skill scripts read-only and accepts only `(plugin, skill, script)` + validated args, never raw code over the wire (3.5, X2, X8) | Agreed (revised) |
| 64 | Runner isolation: internal network, no secrets, Python only, standard library only, argument schemas, baked read-only script allowlist, concurrency and resource limits (3.5, X8) | Agreed (baked allowlist); limits Proposed |
| 65 | Command policy (`allow`, `ask`, `deny`, modes, tiers) lives only in the mod; ADK has no equivalent and nothing is mapped (3.11) | Agreed |
| 66 | ADK adapters and terminology split (3.11) | Proposed |
| 67 | Knowledge access in layers with keyword search first (X5) | Proposed |
| 68 | Testing uses both layers: deterministic pytest and JUnit gate every push, and ADK agent evals test model behavior (O6) | Agreed |
| 69 | Eval details: trajectory as the gate, judged metrics for trends, on-change and scheduled runs in a separate capped Gemini project, synthetic data (O6) | Proposed |
| 70 | Expected-output tests (normalized comparison, stored expected outputs in eval cases) are the default; in-game acceptance tests are optional and later (T5, O6) | Agreed |
| 71 | Skill scripts and plugin content are tested only with ADK evals for now, with no pytest tests for them (O6, T5, X3) | Agreed |
| 72 | The CLI renders a Markdown subset; plans, warnings, and options are never drawn from model markup (K8) | Proposed |
| 73 | Model-written links are clickable, labeled as unverified, with the real host shown and a confirmation before opening (K9) | Agreed; safeguards Proposed |
| 74 | The terminal UI is a separate Forge mod, working name `mc-terminal-ui`, with no network code and no AI knowledge; because ModSync's `client-only` category is opt-in rather than mandatory, `mc-terminal-ui` is a dedicated-server no-op embedded inside `mc-ai-admin-cli.jar` via Forge Jar-in-Jar (`jarJar`) and delivered through `server-client` (3.9, premise 6) | Agreed (revised) |
| 75 | Packet transport uses chunked framing (≤ 24 KB C→S chunks), bounded streaming gzip compression, single in-flight upload per admin with assembly timeout and cleanup, configurable max uncompressed transcript upload size (default 1 MB), per-admin resume rate limiting, and a server→client display payload cap so oversized payloads degrade cleanly in-CLI instead of disconnecting (K14, 3.9) | Agreed |
| 76 | Classification hardening: canonicalize Brigadier aliases and namespaces before matching `deny`/tier rules; propagate `deny` through `execute ... run`; classify privileged `lp` mutations (wildcards, `luckperms.*`, `mcaiadmin.*`, parent/group changes, bulk/import), `schedule function`, command blocks, `run_command` clickEvents, and abusive NBT as Tier 3; re-confirm when the resolved player UUID set changes at execution (3.2 rules 1–2) | Agreed |

---

## 5. Open Decisions

Recommended defaults are used until the owner decides otherwise.

1. **Conversation list details.** *Default: `/list` shows for each local conversation its start time, last activity, a short title taken from the first message, and a marker if it is web-tainted. `/delete` asks one more yes/no question (No preselected) because deleting is permanent, and neither `/delete` nor the automatic 90-day cleanup touches the server's mutation log.*
2. **Dropped conversations.** *Default: idle time, logout, and restart drop the server-side conversation, and the client transcript stays resumable until the admin deletes it. `/new` starts a clean conversation and keeps the previous transcript.*
3. **Plugin layout details (X1).** *Default: a reverse-domain extension namespace based on the repo owner, folders `docs/`, `rules/`, and `agents/` inside it, and an `audience` value per plugin.*
4. **Knowledge access (X5).** *Default: keyword search first, and embeddings only if retrieval quality needs them.*
5. **Script runner (X8).** *Default: Python only, standard library only, baked read-only `.mcai/` scripts invoked by `(plugin, skill, script)` + validated args, one fresh process per call, with a concurrency cap. Optional idea: the adapter stores a script's output under a handle that the plan step can reference, so the model does not copy large outputs such as hundreds of commands.*
6. **Curator requests (X7).** *Default: deterministic triggers, or an admin-confirmed request from the agent, and never a request created by the model alone.*
7. **Scope by release (X10).** *Default: plugin loading and scripts in v1, the curator and plugin sub-agents in phase 2.*
8. **Admin sees full output (A2).** *Default: in explicit lookups the CLI shows the admin the full output, scrollable, up to the server→client display payload cap (3.9) with a clear truncation footer if exceeded, while the model gets the reduced version.*
9. **Plugin version in `/status` (K13).** *Default: `/status` also shows the plugin bundle version, so an admin can tell how old the agent's knowledge is.*
10. **Mod-side tool bridge (3.11).** *Decided in the functional requirements.*
11. **Agent evals (O6).** *Default: tool trajectory is the gate, judged metrics are reports only, evals run on changes to `.mcai/`, prompts, or tools and on a weekly schedule, each case repeats several times, and a separate Gemini project with a spending cap funds them.*
12. **Values set during implementation and kept configurable:** the argument-escalation thresholds (item counts, durations, region volumes, resolved target counts) and which rules raise a tier or only warn, the global token budget, the per-admin web-query budget, the agent's tool-loop step cap, and the transport bounds (chunk size, assembly timeout, max uncompressed transcript size, server→client display cap, and resume cooldown).

---

## 6. Verification Checklist

These assumptions could not be confirmed during design and must be checked on the real setup before relying on them:

1. **Required client mod (3.9):** Forge 1.20.1 rejects clients that lack the mod or have a mismatched version, as intended, and ModSync delivers the `server-client` jar to every client.
2. **CLI keyboard handling (3.9):** key capture, including Shift+Tab and the number and arrow keys, does not conflict with gameplay keys or with the other client mods in the modpack.
3. **Web detection (K9, K10):** in ADK 1.39.1 with `google_search` enabled, confirm the exact `groundingMetadata` shape on both a **non-search turn** (absent/empty so `web_used = false`) and a **search turn** (queries, chunks, and whether source links are redirect URLs), so the adapter cleanly separates non-search turns from malformed/unparseable metadata.
4. **Provider terms and billing:** the current Gemini API paid-tier terms (only archived 2025 versions were seen), the service-specific terms and retention for Google Search grounding, and the per-query grounding cost.
5. **IP bans (3.2 rule 10):** which address the server actually sees for a test connection, given Docker on WSL2 and WireGuard, on `local` and `prod`.
6. **Whitelist:** whether the whitelist is enabled and enforced (no setting was visible in the local compose file).
7. **`describe_command` (K1):** the live command tree gives usage and per-source permission checks for every installed mod, and which mods provide in-game help text.
8. **Client-side history & chunked resume (K14, 3.9):** the mod can sign turns and verify an uploaded transcript, chunked upload succeeds for a multi-turn transcript > 32 KB (above Minecraft 1.20.1's 32,767-byte C→S custom payload limit), oversized/timed-out/corrupted uploads are rejected cleanly in-CLI without disconnecting the player, the service can rebuild an ADK session from it, and a resumed transcript's size against the context window and P4 budget is acceptable. *(ModSync safety for sibling client folders was already confirmed against `client/src/modsync_client/syncer.py`.)*
9. **Target resolution & canonicalization (3.2 rules 1–2):** the mod can canonicalize Brigadier redirects/aliases and namespaces before matching `deny`/tier rules, resolve `@a`, `@e`, and filtered selectors with the admin's source on the server thread without side effects, and detect both count-threshold crossings and player-UUID-set changes on re-resolution at execution.
10. **Plugin spec (X1):** the published `plugin.json` schema can be fetched and vendored for CI validation, and extension folders are ignored cleanly by other runtimes. Also read the Agent Skills spec at agentskills.io, which was not read during design.
11. **ADK skills (X8, 3.11):** `SkillToolset` is marked experimental in 1.39.1 (reading installed `skill_toolset.py` confirmed `BaseCodeExecutor` only receives a self-extracting wrapper blob and `script_timeout` does not apply to `.py`, so we replace `RunSkillScriptTool` in a `SkillToolset` subclass). Confirm that subclassing `SkillToolset` cleanly swaps `RunSkillScriptTool`, that frontmatter fields such as `allowed-tools` load without error, and what changes in 2.x.
12. **Script runner (3.5, X8):** the internal Docker network blocks all internet access from the runner while `mc-ai-admin-sidecar` can still reach it, the runner executes only baked `.mcai/` scripts (rejecting unknown IDs, path traversal, and raw code), sibling helper imports inside a skill folder work, and the isolation/concurrency limits hold on WSL2.
13. **Mod-side tool bridge (3.11):** a service tool can hand a request to the mod and resume with the result (for example with `LongRunningFunctionTool`) within the P2 timeouts.
14. **ADK sessions and grounding (K10, K14):** a session can be rebuilt from a verified transcript with `append_event`, and the grounding metadata exposes the search queries and not only the sources.
15. **ADK evals (O6):** `AgentEvaluator` can load the agent module with test doubles for mod-side tools, a custom metric can check proposed commands, and the cost of a full eval run fits the eval project's budget.
16. **Markdown rendering (K8, 3.9):** whether Modern UI's text engine and Markdown module on 1.20.1 can be used as a dependency of `mc-terminal-ui` on every client, or whether a small parser bundled in `mc-terminal-ui` and drawn with our own layout is simpler, including wrapping, scrolling, and code-block backgrounds.
17. **Jar-in-Jar packaging (3.9):** `mc-ai-admin-cli` embeds `mc-terminal-ui` via Forge 1.20.1 `jarJar`, Forge loads both mods on clients, `mc-terminal-ui` is a clean no-op on the dedicated server without loading client-only classes, and ModSync delivers the single `server-client` jar to every client cleanly.

---

## 7. Future Work (Out of Scope)

Nothing in this section is part of v1 or phase 2, and none of it is scheduled.

### 7.1 Code Execution Sandbox ("Code Mode")

**Relation to X8.** Reviewed skill scripts from `.mcai/` plugins run in the script runner from v1. What this section defers is **model-written, ephemeral code**. If it is ever built, it must not reuse `mc-script-runner` or `McaiRunSkillScriptTool`, which only run pre-baked skill scripts and never accept raw code.

Instead of calling many separate tools, the agent writes a small program that runs in an isolated sandbox and calls a narrow, typed API:

```text
admin message -> LLM writes code -> sandbox runs it
                                    |- reads (Tier 1)   -> mod runs them -> results return to the code
                                    '- changes (Tier 2/3) -> collected into a plan, never executed
plan -> mod: parse, classify, preview, confirm -> executes as the invoking admin (S1)
```

**Why it could help:** fewer tool definitions in the prompt, large outputs filtered inside the sandbox instead of passing through the model (lower token use against the P4 budget, and sensitive data stays out of Gemini), deterministic calculation, and loops and conditionals for tasks such as "a ring of blocks around every online player".

**Constraints for any future implementation:**

1. The sandbox can only emit plans. It never executes changes, and the plan pipeline is unchanged: S1, S5, S7, the tiers, the taint rule, and the 30-command cap all apply.
2. Code is ephemeral: it runs for one request and is discarded. Code that is persisted or deployed stays PR-gated (T2 is unchanged for tools).
3. Real isolation is required: a separate locked-down runtime or process with no network, no filesystem, no secrets, and CPU, memory, and time limits. In-process interpreter sandboxes are not acceptable.
4. The sandbox API is the same set of typed tool functions with JSON schemas that v1 uses. Reads are callable during a run, and changes are only collected. There is no web grounding inside the sandbox.
5. The generated code and its outputs are stored in the mutation log (A1) with the same scrubbing and retention.
6. Model usage counts against the P4 budgets, and sandbox runs have step and time caps.
7. Adding it requires revisiting the container hardening in 3.5 (no code execution in the container), the wording of T2, and the tests in O3 (sandbox-escape and adversarial cases).

**Seams to keep in v1** so the door stays open at low cost:

* define tools as typed functions with JSON schemas, separate from their ADK binding
* keep the mod's plan validation independent of who produced the plan
* keep the read/write split between Tier 1 and Tier 2/3
* keep the mutation log able to store generated artifacts

### 7.2 Other Deferred Items

* The phase 2 plugin curator and PR-based delivery (3.7, X7), plugin-defined sub-agents (X10), and a declarative spec format only if its revisit conditions are met.
* MCP servers and hooks from the agent-plugins-spec (X1), if a safe use is found.
* Moving the service to ADK 2.x (3.11).
* A multi-provider agent (for example OpenAI, Anthropic, or self-hosted Qwen through ADK's `LiteLlm`), possibly offered to other server owners. The mod owns all policy and the service API is framework-neutral, so it is mostly an adapter job. Real work remains for web search (ADK's `google_search` is Gemini-only, so another provider needs its own search option), per-model evals (O6), per-provider data terms (A2), normalized token accounting (P4), and per-owner keys. To keep it cheap, keep Gemini-specific code in the model setup, the grounding extractor, and the usage counter, and avoid Gemini-specific wording in prompts and plugins.
* IP bans on offline players, which need stored last-known IPs (decision 30).
* An egress restriction for the admin container (decision 32).
* Tainting conversations by player-written text (decision 29).
* Native server-driven dialogs if the server moves to Minecraft 1.21.6 or later (3.9).
