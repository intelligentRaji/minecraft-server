# Non-Functional Requirements: In-Game AI Admin Helper (`/ai`)

> **Companion To:**
> - [minecraft_ai_guide_tdd.md](./minecraft_ai_guide_tdd.md)
> - [minecraft_issue_reporter_tdd.md](./minecraft_issue_reporter_tdd.md)
> - [minecraft_ai_messaging_and_storage_tdd.md](./minecraft_ai_messaging_and_storage_tdd.md)
> - [minecraft_ai_doc_curator_tdd.md](./minecraft_ai_doc_curator_tdd.md)
>
> **Target Platform:** Minecraft Forge 1.20.1 (`server-only` mod) + Python 3.12 / Google ADK service  
> **Interface:** In-game chat command `/ai` (admins only)  
> **Status:** Agreed. Non-functional requirements settled with the owner on 2026-12-12. Section 6 lists the technical checks to run before relying on specific assumptions.

---

## 1. Purpose & Scope

The AI admin helper lets server admins describe a task in natural language (for example "give qepeq 32 diamonds") instead of remembering Minecraft, LuckPerms, and Paradigm command syntax. The AI reasons about the request, consults curated knowledge, and proposes commands. The Forge mod validates and executes them.

The helper is also **conversational**: admins can ask what a command does, how a mod or LuckPerms group works, or what the server's current state is, and get an answer without any command being run. Answering and acting share one `/ai` entry point and one conversation (see [3.8](#38-conversational-assistance--knowledge)).

**Terminology.** A **plan** is the ordered list of commands the AI proposes for one request. Nothing in it has run yet; the mod validates, classifies, previews, and executes it as one unit. An **answer** is text only. A turn can produce an answer, a plan, or both. A **conversation** is one admin's continuous exchange with the helper (see K11).

**Names (Agreed).** The server mod is `mc-ai-admin-cli` and its permission node is `mcaiadmin.use`. The service keeps the working name `mc-admin-agent`, and the optional v2 client-only mod is named when it is designed.

* **In scope:** security, safety, confirmation, performance, availability, audit, privacy, deployment isolation, testing, and tool-evolution constraints.
* **Out of scope (next document):** functional requirements such as the `/ai` command surface, the tool catalogue, prompts, and response schemas.
* **Hard constraint:** the AI feature must **never** have permission to modify anything in the `minecraft-server` repository. It is an assistant for admins, not a development agent.

---

## 2. Architectural Premises

1. **No RCON.** The mod runs inside the server and executes commands through the server command dispatcher. The target environment (`local` or `prod`) is implicit: the mod only acts on the server it is installed on.
2. **The service proposes, the mod disposes.** The AI service returns plans containing command strings. The mod parses, classifies, confirms, and executes them. The AI service never executes anything.
3. **Split by trust domain (Agreed).** The existing player-facing `mc-ai-sidecar` keeps `/issue` and the planned `/ask` (GuideBot). The admin helper runs as a separate container and image, `mc-admin-agent`.
4. **No gateway or BFF for now (Agreed).** There is one client (the Forge mod) on a private Docker network, and cross-cutting policy differs per feature. Revisit when a second client type appears, when anything outside the Docker network needs access, or when the mod must manage four or more AI endpoints. Keep each service API versioned (`/api/v1/...`) with its own authentication so a gateway can be added later without changing services.
5. **Shared libraries, not shared processes (Agreed).** Extract only plumbing and mechanisms, never secrets or feature policy, and only when a second consumer exists:
   * `mc-service-common`: token guard, settings base, `/health`, logging, rate-limit building blocks (extract when `mc-admin-agent` is written).
   * `mc-ai-knowledge`: embedding provider, hybrid `sqlite-vec` + FTS5 index, chunking, and a generic proposal-queue + scheduled-curator framework (extract when the second consumer, Guide docs index or tool registry, is built).

6. **Server-only mod in v1 (Agreed).** The `/ai` mod needs no client installation, like `/issue`. Key-driven option selection is an optional client-only add-on planned for v2 (see [3.9](#39-client-experience-roadmap)).

```text
Forge server (mc-core: per-service endpoint config)
   ├── /issue, /ask ──►  mc-ai-sidecar    (player-facing: untrusted input, shared index/embeddings)
   └── /ai          ──►  mc-admin-agent   (admin-facing: no GitHub, no docs write, calls only Gemini)

             both depend on ──►  mc-service-common  (plumbing only)
```

---

## 3. Requirements

### 3.1 Security & Authority

| ID | Requirement | Status |
| :--- | :--- | :--- |
| **S1** | **The AI acts as the invoking admin, never as console.** Commands run with the admin's own `CommandSourceStack`, so the AI can never do more than that admin could type by hand. There is no console or RCON mode. | Agreed |
| **S2** | `/ai` requires the permission node `mcaiadmin.use`, granted through LuckPerms and re-checked on every request. `owner` and `admin` receive it through their `*` wildcard, and `moderator` is granted it explicitly (Agreed). Because of S1, a moderator can only run what their own permissions allow. | Agreed |
| **S3** | **No repo access.** The `mc-admin-agent` container has no repo mount, no git credentials, no Docker socket, and no host filesystem access. Its tools are an explicit allowlist. | Agreed |
| **S4** | **Process isolation (option C).** `mc-admin-agent` is a separate container and image from `mc-ai-sidecar`, with its own token, its own Gemini key or project, and no GitHub secrets or GitHub code. See [3.5](#35-isolation--deployment). | Agreed |
| **S5** | **Command policy is enforced in the mod, not in the prompt.** See [3.2](#32-confirmation-policy--modes). | Agreed |
| **S6** | **Prompt-injection resistance.** Player names, chat, signs, item names, and command output are untrusted data. Only the invoking admin's text is treated as instructions. | Agreed |
| **S7** | Every proposed command is parsed against the live Brigadier command tree before the admin sees it. Unparseable or hallucinated syntax is rejected, not shown. | Agreed |
| **S8** | **Mod-side tools check permissions too.** S1 covers commands, but tools the mod runs itself (the config reader, `describe_command`, status, usage data) act with server privileges. Each such tool checks its own permission node for the invoking player (for example `mcaiadmin.tool.config`), so a moderator cannot read through the AI what they could not read otherwise. Default: the config reader is limited to `owner` and `admin`. | Agreed |

### 3.2 Confirmation Policy & Modes

The mod, never the model, assigns a tier to each parsed command. Classification is by static allowlist of command root and subcommand, with a **default of Tier 3**: a command that is not listed in Tier 1 or Tier 2 is Tier 3 and its warning says "UNCLASSIFIED: impact unknown" (Agreed). The `deny` list can still block any command entirely.

| Tier | Behavior | Examples |
| :--- | :--- | :--- |
| **1. Read** | Runs immediately. Output is returned to the model. | `list`, `lp user <x> info`, `whitelist list`, `data get`, `time query`, `seed` |
| **2. Confirm** | Exact preview; admin runs `/ai confirm` or `/ai cancel`. | `give`, `tp`, `gamemode`, `effect`, `time set`, `weather`, `say`, `whitelist add/remove`, most `lp` user changes, `team`, `scoreboard` writes |
| **3. High impact** | Always requires explicit confirmation, in every mode. `accept`, `auto`, and `allow` rules never skip it. The preview carries a **HIGH IMPACT WARNING** with an explanation of why the command is high impact and how to undo it (see rules 6-9). | `stop`, `op`, `deop`, `ban`, `ban-ip`, `pardon`, `whitelist off`, `save-off`, `reload`, `function`, mass-removal selectors, `lp` changes touching `default`, `owner`, or `admin` groups, `gamerule`, `difficulty`, and `kick` (on `prod`), and unclassified commands |

Classification rules:

1. Classify the **parsed** command, not the raw text. `execute ... run <cmd>` takes the highest tier of anything inside it, and is Tier 3 when the inner command is unclassified.
2. Arguments can escalate a tier: very large counts, `@a` or `@e` selectors, and other configured limits raise the tier or add a warning that shows the resolved targets.
3. A multi-command plan is confirmed as one unit and takes the highest tier of its commands.
4. The confirm preview shows the exact commands, resolved targets, a plain-language effect, the identity it will run as, and an expiry. `/ai confirm` is bound to a plan ID; a changed plan needs a new confirmation.
5. A Tier 2 plan produced in a conversation tainted by web grounding is never run without confirmation, whatever the mode (see K10).
6. **High-impact warning (Agreed: Tier 3 always asks, with a warning and an explanation).** A Tier 3 plan is shown as a visually distinct HIGH IMPACT WARNING block with the exact command(s), the resolved targets, an explanation of why the command is high impact, and the undo path where one exists. The explanation comes from a static catalog owned by the mod, per command and per rule, and not from the model, because model-written text can be wrong or manipulated. Any model commentary is secondary and labeled as such. (Agreed)
7. **Confirmation mechanics.** Tier 3 is confirmed by typing `/ai confirm`, with no buttons and no code (Agreed). Tier 2 offers clickable `[Allow]` and `[Deny]` buttons (Allow first), typed `/ai confirm` and `/ai cancel`, and command suggestions that list the pending options first so the keyboard works with Up, Down, Tab, and Enter (Agreed; verify the suggestion behavior on 1.20.1). `/ai cancel` works for both tiers. A confirmation applies only to the plan currently pending for that admin and expires per Z1. Residual risk: vanilla signs and books can carry click events that run a command as the clicking player, so a planted `/ai confirm` could confirm a pending plan. The risk is low, and the v2 key-driven path removes it because it sends a packet instead of a command.
8. **Standalone plans (Agreed: strict).** Each Tier 3 command is its own plan, so its warning is the only thing on screen and cannot be buried in a batch. A request that needs several Tier 3 commands becomes a queue of plans confirmed one at a time, in order; cancelling one discards the rest of the queue (Agreed).
9. **Tainted conversations (Agreed).** Tier 3 commands may run in a conversation tainted by web grounding (K10), with the same confirmation plus an extra line in the warning: "This conversation used web content; the command may have been influenced by it." The owner declined blocking them.
10. **IP ban guard (Agreed).** `ban-ip` is limited to online players in v1 (Agreed). The mod refuses to run it for private, loopback, or internal addresses (for example Docker, WireGuard, or CGNAT ranges), and the warning shows how many known accounts share the address. Before enabling IP bans, verify on `local` and `prod` which address the server actually sees for a test connection.
11. **Tier 3 confirmation switch (Agreed).** Tier 3 confirmation can be disabled only by a server-wide setting in the helper mod's static config under `server/mods/<slug>/configs/` (default: enabled). It is never per player or per admin, and no mode, `allow` rule, in-game command, or the AI can change it. Changing it follows the repo's static-config workflow (edit on `local`, ship to `prod` through `main` and the baked image). If an admin asks the AI to turn it off, the AI declines and explains that the static config has to be changed through that workflow; it has no tool to edit configs. A non-default value must be documented in the config's `schema.py` with its default and the reason. While disabled, the HIGH IMPACT warning is still printed and the command is still audited; `deny` still blocks, and a web-tainted conversation still asks for confirmation (Agreed).

**Modes (Agreed, modeled on Claude Code's permission modes):**

* Per-admin mode via `/ai mode <ask|accept|auto>`, with admins starting in `ask` (Agreed): `ask` asks for every Tier 2 plan; `accept` runs only Tier 2 plans that match an `allow` rule and asks for the rest; `auto` runs every Tier 2 plan unless an `ask` or `deny` rule matches. In every mode Tier 1 runs, Tier 3 always asks, and a web-tainted conversation asks for every Tier 2 plan.
* Config rules with `allow`, `ask`, and `deny` lists of command patterns. Precedence is **deny > ask > allow**.
* **Invariants (Agreed):** Tier 3 confirmation and `deny` can never be relaxed by any mode, `allow` rule, in-game command, or per-admin setting (`deny` still blocks the command entirely). The one exception is the server-wide static config switch in rule 11. Modes only relax Tier 2. The server config sets a **ceiling**, currently `auto` in every environment (Agreed), so no environment is capped below the top mode; admins can choose a stricter mode, not a looser one. `auto` resets on logout and server restart.
* **Self-protection (Agreed):** the AI cannot run `/ai` subcommands (`mode`, `confirm`, `cancel`, `web`, `conversation`, `reset`, `exit`), so it cannot change modes or confirm its own plans.

| ID | Requirement |
| :--- | :--- |
| **Z1** | Pending plans expire after 60 seconds, are bound to the admin who created them, and are cleared on logout. |
| **Z2** | Plans are capped at 30 commands (configurable), and the agent's tool loop is capped in steps (value set during implementation). |
| **Z3** | Mutating actions report what changed and, where practical, how to undo it. |

### 3.3 Performance & Availability

| ID | Requirement |
| :--- | :--- |
| **P1** | The server tick is never blocked. LLM calls are asynchronous; commands execute on the server thread in small slices. |
| **P2** | Hard timeouts apply, with a "thinking" indicator in chat. |
| **P3** | If the service or Gemini is unavailable, only `/ai` fails, with a clear message. The server and all normal commands are unaffected (fail closed). |
| **P4** | Rate limits and token budgets apply per admin and globally, separately from `/issue` and `/ask` quotas. Starting per-admin values (Agreed, configurable): **200,000 input tokens and 30,000 output tokens per day**. The global budget and the per-admin web-query budget are set during implementation. When a budget is used up, the AI says so; typed commands keep working. |

### 3.4 Audit & Data Handling

| ID | Requirement | Status |
| :--- | :--- | :--- |
| **A1** | **Audit log** written by the **mod** (never by the AI service) so the AI cannot alter it. Each entry records admin, time, request text, proposed plan, confirmation outcome, commands run, and results. **Retention: 90 days**, daily rotated and compressed files, deleted automatically. The log applies the same secret scrubbing as outbound data. The audit folder must be excluded from backups, or backup retention is accepted as the effective limit. | Agreed (90 days) |
| **A2** | **Outbound data handling** (see below). | Agreed |

**A2 details:**

* **Sent as-is:** player nicknames and UUIDs (the model needs real names to build commands). Coordinates are included in each request.
* **Secrets** (tokens, RCON password, keys): scrubbed irreversibly in both directions. They are never substituted back.
* **IP addresses and other values an admin may need to act on:** replaced by stable, request-scoped **handles** such as `{ip:1}`. The mod substitutes the real value back only in an allowlisted set of commands (for example `ban-ip`, `pardon-ip`), after which classification and preview use the real command. Handles never resolve in broadcast commands such as `say`, `tellraw`, or `msg`. Equal values share a handle, so the model can reason about relationships without seeing the value. Explicit admin lookups ("what IP is qepeq on?") are displayed to the admin directly by the mod.
* **Data minimization:** the mod builds context from a fixed field allowlist. Large or sensitive outputs (`banlist ips`, large `data get` results) are truncated or summarized before reaching the model.
* **Service logging:** metadata only (request IDs, timings, token counts). Prompt bodies are never logged. Conversations stay in memory with a TTL.
* **Web access** is limited to Gemini's built-in Google Search grounding (see K9 and K10). There is no custom fetch or search tool, so the service only calls the Gemini API. This is by design, not enforced at the network level (see [3.5](#35-isolation--deployment)).
* **Provider terms:** the admin Gemini project must have billing enabled. Google's archived 2025 terms say paid usage is not used to improve products but is logged briefly for abuse detection; verify against the live terms page. Players are told (first `/ai` use and server rules) that admin AI conversations are processed by Google's API.

### 3.5 Isolation & Deployment

For `mc-admin-agent` (**Agreed**, option C):

* Separate image and container; own token (not `AI_SIDECAR_TOKEN`); own Gemini key or project.
* No volumes except a small data directory; no repo mount, Docker socket, or host paths.
* Non-root user, read-only root filesystem, `cap_drop: ALL`, `no-new-privileges`.
* Private compose network reachable only by the Forge container; no published port.
* **Egress is not restricted for now (Agreed).** The container can reach the internet, so the service must contain no tool that makes arbitrary outbound requests (no fetch or search tools; web grounding runs on Google's side). Docker cannot allowlist domains natively, so a later restriction needs an egress proxy or host firewall rules.
* The knowledge bundle (command reference, role and permission conventions, guardrails distilled from the repo rules and skills) is baked into the image at build time. The service never reads the live repo.
* The compose file, CI image build and publish, and E2E harness follow the existing `mc-ai-sidecar` pattern for `local` and `prod`.

### 3.6 Operations, Testing & Maintainability

| ID | Requirement |
| :--- | :--- |
| **O1** | **Emergency off (Agreed).** Revoking `mcaiadmin.use` live through LuckPerms, or stopping the `mc-admin-agent` container, disables the feature at once with no rebuild. A static `enabled` setting also exists, but it follows the normal static-config workflow. |
| **O2** | Prompts and the knowledge bundle are versioned with the code. CI rebuilds the bundle from the repo rules and skills so it cannot drift. |
| **O3** | Unit tests (JUnit for the mod, pytest for the service) include adversarial cases for S1, S5, and S6. The service gets an E2E suite in the style of `mc-ai-sidecar-e2e`, including an assertion that the image holds no GitHub secrets. |
| **O4** | Replies are paginated to fit chat limits. |
| **O5** | The admin agent uses `gemini-3.5-flash-lite` (Agreed), configurable through the service environment. |

### 3.7 Tool Evolution

The agent's actions are exposed as ADK function tools that return command strings. The mod classifies and executes the output regardless of which tool produced it.

* **v1 (Agreed):** tools are **human-written Python code with pytest tests**, reviewed and shipped through the normal PR, CI, and image path. Parameters are typed and validated. The service records **usage events** (normalized command patterns, admin, time, tier) for phase 2 analysis; this is analytics only and is separate from the authoritative audit log (A1).
* **Phase 2 (Agreed direction, not yet scheduled):**
  * **T1:** The daemon curator may only enqueue requests and draft a tool plus tests as a draft artifact. It can never activate or deploy anything and has no repo access.
  * **T2:** A human exports the draft and opens a PR. CI runs the tests. No AI-authored code runs before PR review and CI.
  * **T3:** Requests are triggered by deterministic aggregation (for example at least N occurrences across M days), never by the model deciding. Queue size and tool count are capped.
  * **T4:** Tool output is only command strings, so the mod always re-classifies it. A tool can never raise its own tier.
  * **T5 (optional):** acceptance tests may run a tool's commands on `mc-forge-local` and assert the result, for example with `execute if block`. Unit tests alone verify structure and bounds, not Minecraft semantics.
  * **T6:** Layers stay separate. Knowledge is static markdown curated in the repo and baked at build time. Built-in tools are human-written code. Curated tools arrive through the PR path.
* **Revisit declarative specs only if** new tools are needed several times a week, non-developers need to author tools, or usage data shows most requests are simple templates. A spec format would then supplement, not replace, code tools.

### 3.8 Conversational Assistance & Knowledge

Admins can chat with the helper (for example "what does `/lp group` do?", "which permission lets moderators teleport?", "who is online right now?") with no command being run. Each turn yields an answer, a plan, or both.

| ID | Requirement | Status |
| :--- | :--- | :--- |
| **K1** | **Grounded answers.** Facts about commands come from live data first: a read-only `describe_command` tool backed by the live Brigadier tree (usage, argument types, and whether the invoking admin may run it) and the baked knowledge bundle. Source priority is live tree > bundle > web grounding > model memory. Web-derived and memory-derived claims are labeled as unverified, and web claims carry source URLs. | Agreed |
| **K2** | **S7 applies to explanations.** Every command shown in an answer is parsed against the live tree, and unparseable examples are not presented as valid. Shown commands are rendered as click-to-suggest (`SUGGEST_COMMAND`): they fill the admin's chat box and never execute. | Agreed |
| **K3** | **Answer turns are read-only.** An answer can only call Tier 1 tools. Anything that changes state must go through a plan and the confirmation policy in [3.2](#32-confirmation-policy--modes). | Agreed (follows from S5) |
| **K4** | **Conversation isolation.** One conversation per admin, held in memory (lifecycle in K11), with no cap on turns or tokens per conversation (Agreed). The per-admin daily budget (P4) and the model's context window are the effective limits; when a conversation outgrows the context window, the admin is asked to reset. An admin can never read another admin's conversation. | Agreed |
| **K5** | **Knowledge sources.** The bundle contains the distilled rules and skills, a command reference, and a build-time snapshot of `docs/`. It is rebuilt in CI (O2) and versioned. The service never reads the live repo (S3). Questions about live server state use Tier 1 read tools, including an allowlisted read-only config reader for current values (default-deny allowlist of exact file paths per mod, secret scrubbing, size cap, requested keys only). | Agreed |
| **K6** | **No topic restriction.** Classifying a question's scope is unreliable and would cause false refusals, so cost is controlled by per-admin token and web-query budgets (P4), not by topic policing. Safety rules (S1-S7 and the tiers) apply regardless of topic. | Agreed |
| **K7** | **Audit.** Q&A turns are logged under A1 with the same retention and scrubbing, because answers influence admin decisions. | Agreed |
| **K8** | **Chat UX.** Plain chat text (no Markdown), paginated per O4, with a clear separation between "answer" and "proposed plan" and a source label from K1. | Agreed |
| **K9** | **Web grounding.** Only Gemini's built-in Google Search grounding is allowed, with no custom fetch or search tool. It is available in answer turns and in plan turns (see K10). Queries and source URLs are recorded in the audit log (K7). A separate `web_enabled` kill switch and a per-admin web-query budget apply. Queries are generated inside Google's pipeline and cannot be filtered beforehand, so the instructions tell the model to keep them generic. Grounding has its own service-specific terms and per-query billing, to be verified before enabling. Source links shown to the admin come from the grounding metadata, never from text written by the model, and are clickable (http and https only). The first time web grounding is used in a conversation, the admin sees a one-time note that plans changing anything will now ask for confirmation. | Agreed |
| **K10** | **Taint rule.** Once a conversation has used web grounding, it is *tainted*: every plan with Tier 2 commands in that conversation requires confirmation, even in `accept` or `auto` mode, until the conversation ends (K11). The preview is labeled "based on web information". Tier 1 reads still run immediately, and the Tier 3 rules in [3.2](#32-confirmation-policy--modes) still apply. The mod holds the flag, so later requests cannot clear it. The service reports `web_used` when the response carries grounding queries or sources; if grounding was enabled and the metadata is missing or unparseable, the conversation is treated as tainted. `/ai web off` disables web for the current conversation. The preview always shows the exact commands generated by the mod; the model's plain-language effect description is secondary and labeled as such. | Agreed |
| **K11** | **Conversation lifecycle.** The mod owns the conversation: one active conversation per admin, identified by a mod-issued conversation ID. A new conversation starts with the first `/ai <message>` when none is active. It ends on `/ai conversation --reset` (alias `/ai reset`), after **30 minutes of inactivity** (sliding), on the admin's **logout or disconnect**, on server or service restart, when the model's context window is exceeded (see K4), or when the admin loses the `/ai` permission. A new conversation starts with empty context, clears the web taint and `/ai web off`, and discards pending plans. The service never extends a conversation on its own. Every audit entry carries the conversation ID. | Agreed |
| **K12** | **Chat mode.** `/ai` toggles an AI mode in which the invoking admin's ordinary chat messages go to the AI instead of public chat, so no `/ai` prefix is needed. The server cancels the chat event at the highest priority so other players, Paradigm, and chat logs do not receive the message. Slash commands still run normally, and a pending Tier 2 prompt also accepts `y` and `n`. A persistent indicator shows the mode is on; `/ai exit`, the K11 timeout, or logout leaves it. Messages are subject to the vanilla 256-character limit. Event cancellation on a dedicated server and the absence of leaks to Paradigm or logs must be tested on the exact Forge 1.20.1 setup before relying on it. The input box stays vanilla chat, so the indicator uses the action bar or a message prefix. If the tests fail, only chat mode is dropped. | Agreed for v1, subject to the tests |
| **K13** | **Conversation state.** `/ai conversation --status` shows the current mode, whether web is on, whether the conversation is tainted, the conversation ID, any pending plan, and the remaining daily budget. `/ai reset` is an alias of `/ai conversation --reset`. In the v2 CLI client mod, this state is shown under the prompt line. | Agreed |

### 3.9 Client Experience Roadmap

* **v1 (Agreed): server-only.** The `/ai` mod needs no client installation. Confirmation and conversation use clickable buttons, typed commands, command suggestions, and the chat mode (K12).
* **v2 (Agreed direction): optional client-only mod** for a terminal-like experience, where options are chosen with number keys, arrow keys, or another configured key. Tier 2 prompts preselect `[Allow]`; Tier 3 prompts preselect nothing. Requirements:
  * A separate client-only mod distributed by ModSync in the `client-only` category. `mc-core` and the admin helper mod stay server-only.
  * The server side keeps working with unmodded clients. It detects whether the client has the mod's network channel and otherwise uses the v1 behavior (verify Forge 1.20.1 optional-channel support during v2 design).
  * Decisions travel as a packet bound to the plan ID, not as a chat command, so click events on signs or books cannot forge them.
  * Key capture must not interfere with gameplay keys; the details belong in the v2 design.
* **Existing mods:** a survey on 2026-12-12 (Chat Plus, MacroMenu, Limitless Chat, Better Forge Chat forks) found none that provides a prompt with key-driven option selection, so v2 is custom work.
* **Minecraft upgrade:** version 1.21.6 and later offer native server-driven dialogs with yes/no confirmation. Revisit if the server moves off 1.20.1.

---

## 4. Decision Log

| # | Decision | Status |
| :--- | :--- | :--- |
| 1 | Execution identity: invoking admin, no console fallback (S1) | Agreed |
| 2 | Three tiers (read / confirm / high impact with always-confirm) plus per-admin modes with `allow`/`ask`/`deny` rules | Agreed |
| 3 | Mode invariants (deny always wins, Tier 3 confirmation never relaxed except by the static config switch, configurable ceiling, `auto` resets) | Agreed |
| 4 | Process isolation: separate container and image (option C) | Agreed |
| 5 | No gateway or BFF; versioned service APIs; revisit triggers in [section 2](#2-architectural-premises) | Agreed |
| 6 | Split services by trust domain; shared libraries extracted only when a second consumer exists | Agreed |
| 7 | v1 tools are human-written, tested Python; phase 2 tools arrive through a human PR | Agreed |
| 8 | Nicknames and UUIDs sent as-is; coordinates included in each request | Agreed |
| 9 | Secrets scrubbed irreversibly; IPs replaced by scoped, reversible handles | Agreed |
| 10 | Audit log retention: 90 days, written by the mod | Agreed |
| 11 | Conversational Q&A in the same `/ai` command, with read-only answer turns (K3) | Agreed |
| 12 | Answers grounded in the live command tree and the baked bundle; unverified claims labeled (K1) | Agreed |
| 13 | No topic restriction for chat; cost controlled by budgets (K6) | Agreed |
| 14 | Web: built-in Google Search grounding only, in answer and plan turns, with the taint rule (K9, K10) | Agreed |
| 15 | Conversation lifecycle: 30-minute sliding inactivity timeout; logout ends the conversation (K11) | Agreed |
| 16 | Taint is conversation-level and sticky until the conversation ends, with `/ai web off` (K10) | Agreed |
| 17 | Tier 3 is high impact: always confirmed, in every mode, with a HIGH IMPACT WARNING and an explanation of why (3.2) | Agreed |
| 18 | Tier 3 explanations are mod-owned, and unclassified commands default to Tier 3 with an "impact unknown" warning (3.2 rule 6 and default) | Agreed |
| 19 | Tier 3 may run in web-tainted conversations, with an extra warning line; no block (3.2 rule 9) | Agreed |
| 20 | Helper mod is server-only in v1; key-driven option selection comes as an optional client-only mod in v2 (3.9) | Agreed |
| 21 | Tier 3 is confirmed by typing `/ai confirm`, with no code (3.2 rule 7) | Agreed |
| 22 | Tier 2 confirmation via buttons, typed commands, and suggestions (3.2 rule 7) | Agreed |
| 23 | Standalone Tier 3 plans, strict: one Tier 3 command per plan (3.2 rule 8) | Agreed |
| 24 | Chat mode in v1 (K12), server-only, subject to testing on the exact Forge 1.20.1 setup | Agreed |
| 25 | Tier 3 contents: `lp` user changes Tier 2; `lp` changes touching `default`, `owner`, or `admin` groups Tier 3; `gamerule`, `difficulty`, and `kick` Tier 3 on `prod` | Agreed |
| 26 | `execute` is Tier 3 when the inner command is unclassified | Agreed |
| 27 | Separate Gemini project for the admin agent, with billing enabled and a spending cap | Agreed |
| 28 | Live config reads: the bundle explains settings and an allowlisted read reports current values (K5) | Agreed |
| 29 | Player-written text does not taint a conversation in v1 | Agreed |
| 30 | IP bans cover online players only in v1; the mod does not store last-known IPs | Agreed |
| 31 | IP ban guard: refuse private and internal addresses, show the account count (3.2 rule 10) | Agreed |
| 32 | No egress restriction for the admin container for now; no outbound-request tools in the service (3.5) | Agreed |
| 33 | Mode ceiling is `auto` in all environments, including `prod` (3.2 invariants) | Agreed |
| 34 | Tier 3 confirmation can be disabled only by a server-wide static config switch, never per player, never by the AI (3.2 rule 11) | Agreed |
| 35 | The AI cannot run `/ai` subcommands (`mode`, `confirm`, `cancel`, `web`, `conversation`, `reset`, `exit`), so it cannot change modes or confirm its own plans | Agreed |
| 36 | Mode definitions: `ask`, `accept`, and `auto` as worded in 3.2; admins start in `ask` | Agreed |
| 37 | While the Tier 3 switch is off: warning still printed, command still audited, `deny` still blocks, tainted conversations still ask (3.2 rule 11) | Agreed |
| 38 | Conversation state via `/ai conversation --status`; `/ai reset` aliases `/ai conversation --reset`; v2 CLI shows state under the prompt line (K13) | Agreed |
| 39 | Moderators may use `/ai`; S1 limits them to their own permissions (S2) | Agreed |
| 40 | Model: `gemini-3.5-flash-lite` (O5) | Agreed |
| 41 | Starting limits: 200k input and 30k output tokens per admin per day, 30 commands per plan, no per-conversation cap, 60 s pending-plan expiry (P4, Z1, Z2, K4) | Agreed |
| 42 | Names: mod `mc-ai-admin-cli`, permission node `mcaiadmin.use` | Agreed |
| 43 | Mod-side tools check their own permission nodes, so moderators cannot read through the AI what they could not read otherwise (S8) | Agreed |

---

## 5. Open Decisions

None. The remaining values are set during implementation and kept configurable: the global token budget, the per-admin web-query budget, and the agent's tool-loop step cap.

---

## 6. Verification Checklist

These assumptions could not be confirmed during design and must be checked on the real setup before relying on them:

1. **Chat mode (K12):** cancelling the chat event works on the dedicated Forge 1.20.1 server, and neither Paradigm nor the server logs receive the message.
2. **Tier 2 keyboard flow (3.2 rule 7):** the command suggestion list behaves as described on 1.20.1.
3. **Web detection (K9, K10):** ADK exposes the grounding metadata the `web_used` flag depends on, and what the source links look like (they may be redirect links).
4. **Provider terms and billing:** the current Gemini API paid-tier terms (only archived 2025 versions were seen), the service-specific terms and retention for Google Search grounding, and the per-query grounding cost.
5. **IP bans (3.2 rule 10):** which address the server actually sees for a test connection, given Docker on WSL2 and WireGuard, on `local` and `prod`.
6. **Whitelist:** whether the whitelist is enabled and enforced (no setting was visible in the local compose file).
7. **`describe_command` (K1):** the live command tree gives usage and per-source permission checks for every installed mod, and which mods provide in-game help text.
8. **Forge optional channel (3.9):** Forge 1.20.1 lets the server-side mod detect clients without the v2 client mod.
