# Functional Requirements Document (FRD): In-Game AI Admin Helper (`/ai`)

> **Status:** Draft — FRD-1 (`#77`) complete; FRD-2 (`#78`) and FRD-3 (`#79`) pending  
> **Tracks:** Sub-Epic [#69](https://github.com/intelligentRaji/minecraft-server/issues/69) (`[M0 / FRD]`)  
> **Companion Documents:**
> - [minecraft_ai_admin_helper_nfr.md](./minecraft_ai_admin_helper_nfr.md) *(Agreed Non-Functional Requirements)*
> - [minecraft_ai_admin_helper_hld.md](./minecraft_ai_admin_helper_hld.md) *(High-Level Design)*
> - [minecraft_ai_admin_helper_spikes.md](./minecraft_ai_admin_helper_spikes.md) *(Milestone 0 Empirical Spike Findings)*
> - [minecraft_ai_admin_helper_plan.md](./minecraft_ai_admin_helper_plan.md) *(Milestone Implementation Plan)*

---

## 1. CLI Entry Point, Screen Layout & Keyboard Contract (`#77` / FRD-1)

### 1.1 Two-Mode Terminal Model: Shell Mode vs. `/ai` Agent Session
`mc-terminal-ui` acts like an in-game developer terminal (analogous to opening a terminal in VS Code and running `agy` or `claude`):

1. **Opening the Terminal (Keybinding — No Command Required):**
   - Pressing a configurable Minecraft keybinding (default **`~` / Grave** or **`F8`**, configurable in Minecraft Controls & `/settings`) opens the `mc-terminal-ui` overlay directly in **Shell Mode** (`mc> `).
   - *(Convenience shortcut)* Running `/ai` from vanilla Minecraft chat also opens the terminal and immediately attempts to enter an `/ai` session.
2. **Shell Mode (`mc> ` — Default Terminal State):**
   - **Input without `/` prefix:** Sends a normal Minecraft chat message (works just like standard chat).
   - **Standard `/<cmd>` input:** Executes as a regular Minecraft command (e.g., `/list`, `/home`, `/tp ...`).
   - **Session launcher `/ai`:** Requests an interactive **AI Admin Session** (`StartAiSessionPacket` C→S). *(Future mods such as `/issue` or `/ask` can register their own session launchers with `mc-terminal-ui` in the same way.)*
   - **Authorization (`S2`):** On `/ai`, the server checks LuckPerms permission `mcaiadmin.use`:
     - If granted: the server replies with `AiSessionStartedPacket` (S→C) containing the admin's session snapshot (active mode, server mode ceiling, web state, taint flag, conversation ID, context estimate, pending plan/queue if any, remaining daily budgets, and loaded `.mcai/` plugin bundle version), and the terminal transitions into **AI Admin Session Mode** (`ai> `).
     - If denied: the terminal prints `[CLI ERROR] You do not have permission to start an /ai session.` and remains in Shell Mode.
3. **AI Admin Session Mode (`ai> ` — Active `mc-ai-admin-cli` Session):**
   - **Input without `/` prefix:** Sent directly as a prompt message to the **AI Admin agent** (except whole-input `confirm`/`cancel` while a plan is pending; see §1.4).
   - **Input with `/` prefix:** Handled strictly locally as an in-session CLI command (`/settings`, `/status`, `/web`, `/new`, `/list`, `/resume`, `/delete`, `/exit`; see §2).
   - **`/exit`:** The **only** way to leave AI Admin Session Mode (`ai> `) and return to **Shell Mode** (`mc> `). Keeps the server-side conversation alive until its 30 m idle timeout or logout.
   - **`ESC`:** Hides/closes the terminal overlay back to the game **without** exiting the `/ai` session; pressing the terminal keybinding again reopens directly into your active `/ai` session (`ai> `).
   - **Session Open Housekeeping (`K14`):** Entering `/ai` automatically prunes local transcript files whose `last_activity_at` exceeds the admin's configured retention period (default **90 days**).

### 1.2 Screen Anatomy (`mc-terminal-ui` Shell)
`mc-terminal-ui` renders a full-height, dark semi-transparent overlay (`isPauseScreen() == false`) divided into four vertical regions. In **Shell Mode** (`mc> `), the bottom status bar shows `Shell Mode (chat & commands) | Type /ai to start AI Admin session`; in **AI Admin Session Mode** (`ai> `), it displays the full `/ai` status bar:

```text
+------------------------------------------------------------------------------+
| /ai Admin Session  [conv: a7f3c912]   [plugins: v0.1.0]         [ESC: Close] |
+------------------------------------------------------------------------------+
|                                                                              |
|  Scrollable Output Stream (never paginated — O4; mouse wheel / PgUp / PgDn)  |
|   - Untrusted AI Answer Blocks (K1 source badge + K8 Markdown + K9 links)    |
|   - Trusted Mod Blocks (Tier 2 previews, Tier 3 HIGH IMPACT WARNINGs,        |
|     /status summaries, /list pickers, error notices, insertable cmd chips)   |
|                                                                              |
+------------------------------------------------------------------------------+
| ai> [Prompt input — message AI, /command, or confirm/cancel]                 |
+------------------------------------------------------------------------------+
| Mode: ACCEPT (Shift+Tab) | Web: ON | Taint: CLEAN | Ctx: ~2.4k/1M |          |
| Plan: none | Budget: 184k/200k tok, 38/40 web | Plugins: v0.1.0              |
+------------------------------------------------------------------------------+
```

### 1.3 Keyboard Capture & Focus Contract (Validated in Spike 6 Check 2)
All key handling runs inside `mc-terminal-ui`'s `Screen.keyPressed()` (and `charTyped()` for empty-input quick-select digits) **before** delegating to `EditBox`, returning `true` on handled keys so nothing leaks to gameplay keybinds or other installed client mods:

| Key / Shortcut | Behavior | Notes |
| :--- | :--- | :--- |
| **`Shift+Tab`** *(configurable in `/settings`)* | Cycles active mode: `ask` → `accept` → `auto` → `ask`, skipping any mode above the server's ceiling. Sends `SetModePacket` (C→S). | Always intercepted even while prompt `EditBox` is focused. |
| **`Up` / `Down`** | When a choice prompt (Tier 2 `[Allow]`/`[Deny]`, `/list`, `/resume`, `/delete`, `/settings`) is active, moves highlight. Otherwise navigates local prompt input history. | Never leaks to gameplay. |
| **`Enter` / `KP_Enter`** | If prompt input is non-empty, submits input (CLI command, whole-input `confirm`/`cancel`, or AI prompt). If prompt input is empty and a choice list/Tier 2 preview is active, activates the highlighted option. | For Tier 3, **nothing is preselected**; pressing `Enter` on empty input does nothing. |
| **Digits `1`–`9`** | When prompt input is **empty** and an active choice list/Tier 2 prompt is displayed, immediately selects option `N` (`1` = `[Allow]`, `2` = `[Deny]` for Tier 2). Consumed in both `keyPressed()` and `charTyped()` so the digit is not typed into `EditBox`. | Disabled for Tier 3 (must type `confirm` or `cancel`). |
| **`PageUp` / `PageDown` / Mouse Wheel** | Scrolls the output stream smoothly. | Auto-scrolls to bottom on new output unless the admin manually scrolled up. |
| **`ESC`** | Hides/closes the terminal overlay back to the game (or closes an open modal such as the link-confirmation modal first). | Does **not** exit an active `/ai` session — reopening the terminal resumes directly in `ai> ` (only `/exit` returns to Shell Mode `mc> `). Server conversation remains alive until 30 m idle timeout or logout. |

### 1.4 Whole-Input `confirm` / `cancel` Recognition (NFR `3.2` Rule 7)
- When a plan is pending for the admin, `mc-ai-admin-cli` inspects submitted prompt text **before** sending it as an AI message:
  - If the trimmed input equals `confirm` (case-insensitive) as the **entire** input: converts it into a `PlanDecisionPacket(planId, CONFIRM)` (valid for both Tier 2 and Tier 3).
  - If the trimmed input equals `cancel` (case-insensitive) as the **entire** input: converts it into a `PlanDecisionPacket(planId, CANCEL)` (cancels the pending plan and discards any remaining Tier 3 queue).
- In all other cases (no pending plan, or extra words like `"please confirm what this does"`), the text is treated as an ordinary user message to the AI.
- **No chat fallback:** There is no `/ai confirm` or `/ai cancel` Minecraft command; the server accepts plan decisions **exclusively** via `PlanDecisionPacket`.

---

## 2. In-CLI Command Surface (`#77` / FRD-1)

### 2.1 Parsing & Error Rules
- Inside the CLI, any input whose first non-whitespace character is `/` is handled **strictly locally** as a CLI command (never forwarded to the AI and never executed as a Minecraft command).
- **No `--` flags:** CLI commands never accept `--flag` or `-f` options. Choices use interactive keyboard pickers (`Up`/`Down`/`Enter`).
- **Unknown command or invalid arguments:** Displays a local Trusted Error Block without contacting the server or AI:
  ```text
  [CLI ERROR] Unknown command "/foo".
  Available commands: /settings, /status, /web, /new, /list, /resume, /delete, /exit
  ```
- **Self-protection (`3.2`):** Because CLI commands are client-handled and translate to typed C→S packets where needed, the AI can never invoke `/settings`, `/web`, `/new`, `/resume`, `/delete`, or mode changes.

### 2.2 Command Specifications

| Command | Syntax | Transport | Behavior & UI Layout |
| :--- | :--- | :--- | :--- |
| **`/settings`** | `/settings` | Local + optional `SetModePacket` | Opens an interactive two-section settings panel navigated with `Up`/`Down`/`Enter`:<br>1. **Admin CLI Preferences** (`mc-ai-admin-cli` client config):<br>   - `Start mode`: cycles `ask` / `accept` / `auto` (default `accept`; clamped by server ceiling; note shown: *"Applies on next login/restart; Shift+Tab changes current session only."*).<br>   - `Current session mode`: sets active session mode directly (sends `SetModePacket`, clamped by server ceiling).<br>   - `Mode cycle key`: captures replacement keybind (default `Shift+Tab`).<br>   - `Transcript retention`: cycles `7d` / `30d` / `90d` / `180d` / `365d` (default `90d`).<br>2. **Terminal UI Preferences** (`mc-terminal-ui` client config):<br>   - `Prompt style`: `classic (> )` / `compact (>)`.<br>   - `Output width`: `auto` / `80` / `100` / `120` columns.<br>   - `Status bar`: `visible` / `hidden` (default `visible`).<br>   - `Scroll speed`: `1` / `3` / `5` lines per notch (default `3`).<br>Footer note: *"Security, budgets, tiers, and ceilings are server-managed and cannot be changed here."* |
| **`/status`** | `/status` | `RequestStatusPacket` (C→S) → `StatusSnapshotPacket` (S→C) | Renders a Trusted Key-Value Panel with live server-verified state:<br>- **Mode:** `<ask\|accept\|auto>` *(server ceiling: `<ceiling>`, start pref: `<pref>`)*<br>- **Web Grounding:** `ON` / `OFF (conversation)` / `DISABLED (server kill switch)` / `PAUSED (daily web-query cap reached)`<br>- **Conversation Taint:** `CLEAN` or `TAINTED (web grounding used — all Tier 2 plans require confirmation)`<br>- **Conversation ID:** `<uuid-short>` *(active `<Xm>` / idle timeout `30m`)* or `none (starts on first message)`<br>- **Approx. Context Size:** `~<tokens> tokens (<pct>% of model window)` + warning if ≥ 70%<br>- **Pending Plan:** `none` or `Plan <id> (Tier <2\|3>, expires in <N>s, queue: <pos>/<total>)`<br>- **Daily Budget Remaining:** `Tokens: <rem_in>/<cap_in> in, <rem_out>/<cap_out> out` · `Web queries: <rem_web>/<cap_web>` *(resets 00:00 UTC)*<br>- **Plugin Bundle:** `<version>` (`<count>` plugins loaded) |
| **`/web`** | `/web` \| `/web off` \| `/web on` | `SetWebPreferencePacket` (C→S) → `StatusSnapshotPacket` (S→C) | - Bare `/web`: prints current web grounding state and usage (`Usage: /web off \| /web on`).<br>- `/web off`: disables Google Search grounding for the **current conversation** (persisted in signed transcript per `K11`/`K14`). Prints: `[CLI] Web grounding turned OFF for this conversation.`<br>- `/web on`: re-enables web grounding for the current conversation **only if** server `web_enabled=true` and daily web-query budget is not exhausted. **Never clears sticky taint.** If blocked by server kill switch or cap, prints the exact server reason. |
| **`/new`** | `/new` | `NewConversationPacket` (C→S) | Closes the active server session, discards any pending plan or Tier 3 queue, keeps the previous local transcript file intact on disk, and starts a fresh untainted conversation with web grounding restored to default (`ON` if server `web_enabled=true`). Prints: `[CLI] Started new conversation (<new-id>). Previous transcript saved locally.` |
| **`/list`** | `/list` | Local only | Scans local transcript files for the current environment/server, sorted by `last_activity_at` descending. Opens an interactive `Up`/`Down`/`Enter` picker showing one row per conversation:<br>`<YYYY-MM-DD HH:MM>  (last: <relative>)  "<short title, max 48 chars>"  [WEB]  [VIEW-ONLY]`<br>- `[WEB]` shown if `web_tainted == true`.<br>- `[VIEW-ONLY]` shown if `key_id` is retired or environment mismatches.<br>Pressing `Enter` opens a **read-only transcript viewer** (scroll with wheel/`PgUp`/`PgDn`, `ESC` to return). |
| **`/resume`** | `/resume` | Local picker → Chunked C→S upload (`ResumeStartPacket` + `ResumeChunkPacket`) → `SessionResumedPacket` or `ErrorNoticePacket` | Opens the same `Up`/`Down`/`Enter` picker as `/list`. On `Enter`:<br>1. Compresses local transcript with gzip and streams in `≤ 24 KB` chunks (Spike 6 Check 8).<br>2. Server verifies HMAC chain, `admin_uuid`, `environment`, `key_id`, and uncompressed cap (`≤ 1 MB`), discards any active pending plan/queue (`K11`), and asks `mc-ai-admin-sidecar` to evict any active session and rebuild via `append_event` (Spike 2 Check 14).<br>3. On success: restores conversation history in the CLI stream, updates status bar (including sticky taint & `/web off`), and prints `[CLI] Resumed conversation <id> (<N> turns, ~<tokens> tokens).`<br>4. On failure (**never disconnects player**): prints a clean Trusted Error Block (exact messages in §4.5). |
| **`/delete`** | `/delete` | Local only | Opens the same `Up`/`Down`/`Enter` picker as `/list`. Selecting a transcript opens a confirmation prompt with **`[No]` preselected**:<br>`Delete local transcript "<title>" (<date>)? [No]  [Yes]`<br>`Note: This permanently removes the local file only; server mutation logs are unaffected.`<br>Choosing `[Yes]` deletes the local JSON file and prints `[CLI] Deleted local transcript <id>.` |
| **`/exit`** | `/exit` | Local only | The **only** way to exit **AI Admin Session Mode** (`ai> `) and return to **Shell Mode** (`mc> `) so normal chat and Minecraft commands work again. Active server conversation and pending plans remain alive until 30 m idle timeout, 60 s plan expiry, or logout. *(In Shell Mode, `/exit` closes the terminal overlay.)* |

---

## 3. Status Bar Under the Prompt (`#77` / FRD-1)

Rendered directly beneath the prompt input box (toggleable in `/settings`, default **visible**). Updates immediately on every `StatusSnapshotPacket`, mode change, turn completion, or pending-plan tick.

### 3.1 Compact Layout
```text
Mode: ACCEPT | Web: ON | Clean | Conv: a7f3c912 | Ctx: ~2.4k | Plan: none | Budget: 184k tok · 38/40 web | Plugins: v0.1.0
```

### 3.2 Field States & Warning Thresholds

| Field | Normal Display | Warning / Alert Display |
| :--- | :--- | :--- |
| **Mode** | `Mode: ASK` / `ACCEPT` / `AUTO` | `AUTO` highlighted in amber so elevated auto-execution is always unmistakable. |
| **Web** | `Web: ON` (green) | `Web: OFF` (gray, `/web off`), `Web: CAP` (amber, daily web-query cap reached), `Web: DISABLED` (gray, server kill switch). |
| **Taint** | `Clean` (muted) | **`[WEB-TAINTED]`** (amber badge) — persists for life of conversation including after `/resume`. |
| **Conv ID** | `Conv: <8-char id>` | `Conv: new` when no conversation has started yet. |
| **Context Size** | `Ctx: ~<N>k` | Amber `Ctx: ~<N>k (70%+)` when approaching model window; Red `Ctx: NEAR LIMIT — run /new` at ≥ 90%. |
| **Pending Plan** | `Plan: none` | `Plan: Tier 2 (42s)` (cyan) or **`Plan: TIER 3 (1/2, 51s)`** (red bold). |
| **Daily Budget** | `Budget: <rem>k tok · <rem>/<cap> web` | Amber when < 20% remaining; Red `BUDGET EXHAUSTED` at 0. |
| **Plugins** | `Plugins: <version>` | Shows baked `.mcai/` bundle version (e.g., `v0.1.0` or commit short-SHA). |

---

## 4. Visual Structure, Safeguards & Exact Copy (`#77` / FRD-1)

### 4.1 Untrusted AI Answer Region (NFR `S6`, `K1`, `K2`, `K8`, `K9`)
- **Clean Terminal Visual Distinction:**
  - **Admin-sent messages** render in a distinct highlight color (e.g., bright white/cyan with `ai> ` prefix) so user prompts stand out immediately in the scroll stream.
  - **AI answers** render in default terminal light-grey without a heavy `"AI RESPONSE"` header banner, accompanied by a compact **K1 source badge**.
  - **Mod-owned Trusted Blocks** (`PROPOSED PLAN`, `HIGH IMPACT WARNING`, `/status`, error notices) render inside distinct bordered panels with solid header accents so plain grey AI prose can never visually mimic a plan preview, warning, or button (`S6`, `K8`).
- **Universal Sanitization (`S6`, `K8`):** Minecraft `§` formatting codes, obfuscation (`§k`), and ASCII/Unicode control characters are stripped from all AI text **and** from all untrusted dynamic fields (player names, item names, command args, AI commentary) rendered inside Trusted Blocks.
- **Markdown Subset (`K8`, Spike 1 Check 16):** Rendered via `mc-terminal-ui`'s bundled lightweight parser (not Modern UI): bold, italic, strikethrough, headings (`#`–`###`), bullet/numbered lists, blockquotes, inline code, fenced code blocks (shaded background), links, and flattened tables (`Col: Value` lines). Images are ignored.
- **K1 Source Labels** *(compact badge on the AI turn, ordered by highest-authority source used)*:
  - `[SOURCE: LIVE SERVER]` — backed by live Brigadier `describe_command` or Tier 1 read tools.
  - `[SOURCE: KNOWLEDGE BUNDLE]` — backed by baked `.mcai/` plugin docs/references.
  - `[SOURCE: WEB (UNVERIFIED)]` — includes Gemini Google Search grounding (`web_used = true`); source links listed below the answer.
  - `[SOURCE: AI MEMORY (UNVERIFIED)]` — no live tool, bundle, or web grounding cited.
- **K2 Insertable Command Chips:** Only commands verified by the server against live Brigadier appear as selectable chips below the answer:
  ```text
  [Insert command into prompt]  /forge tps   /lp user Steve info
  ```
  Selecting a chip copies the command text into the prompt box; it **never executes** automatically.
- **K9 Link Labels & Click-Confirmation Modal:**
  - **Grounding source links** *(Spike 2 Check 3/14 — Google returns `grounding-api-redirect` URLs)*:
    ```text
    Sources (Google Search):
      [SOURCE] minecraftforge.net (vertexaisearch.cloud.google.com — Google grounding redirect)
    ```
  - **Model-written links inside answer text:**
    ```text
    Minecraft Wiki — link from the AI (unverified) (minecraft.wiki)
    ```
  - **Scheme & Hover:** Only `http://` and `https://` URLs are clickable (all other schemes rendered as plain text). Hovering displays the full raw URL tooltip. Links are **strictly prohibited** inside plan previews, warnings, and decision options.
  - **Click-Confirmation Modal** (`[Cancel]` preselected):
    ```text
    +--------------------------------------------------------------+
    | OPEN EXTERNAL LINK?                                          |
    |                                                              |
    | You are about to open this URL in your system browser:       |
    | https://example.com/path?query=...                           |
    |                                                              |
    | Warning: Verify the host before opening. AI-generated links  |
    | may contain unexpected query parameters.                     |
    |                                                              |
    |                 [ Cancel ]    [ Open in Browser ]            |
    +--------------------------------------------------------------+
    ```
- **One-Time First-Web-Use Notice** *(shown once per conversation on the first turn where `web_used = true`)*:
  ```text
  [NOTICE] Web grounding was used in this conversation. To protect the server,
  every plan that changes server state will now ask for confirmation (even in
  accept or auto mode) until you start a new conversation with /new.
  ```

### 4.2 Tier 2 Plan Preview (Trusted Block)
Drawn exclusively by `mc-ai-admin-cli` from structured server packets (`[Allow]` preselected):

```text
+==============================================================================+
| PROPOSED PLAN — TIER 2 (CONFIRM)           Plan ID: p-8421 | Expires: 58s    |
| Run as: Wakaria                                                              |
| [!] BASED ON WEB INFORMATION (confirmation required in all modes)  <-- if tainted
+------------------------------------------------------------------------------+
| Commands (2):                                                                |
|   1. /gamemode creative Alex                                                 |
|   2. /give Alex minecraft:oak_planks 64                                      |
|                                                                              |
| Resolved Targets:                                                            |
|   Players (1): Alex                                                          |
|                                                                              |
| AI summary (unverified): Switch Alex to Creative and give 1 stack of planks. |
+------------------------------------------------------------------------------+
|   > [1] Allow      [2] Deny        (Enter to Allow, or type confirm/cancel)  |
+==============================================================================+
```

### 4.3 Tier 3 `HIGH IMPACT WARNING` Block (Trusted Block)
Each Tier 3 command is a **standalone 1-command plan** (`3.2` rule 8). **Nothing is preselected**; the admin must type `confirm` or `cancel` (server rejects `ALLOW`):

```text
+==============================================================================+
| !!! HIGH IMPACT WARNING — TIER 3 !!!       Plan ID: p-8422 | Expires: 59s    |
| Standalone Plan 1 of 2 (cancelling discards the remaining 1 queued plan)     |
| Run as: Wakaria                                                              |
+------------------------------------------------------------------------------+
| Command:                                                                     |
|   /op Steve                                                                  |
|                                                                              |
| Resolved Targets:                                                            |
|   Players (1): Steve                                                         |
|                                                                              |
| Why this is high impact (mod policy):                                        |
|   Grants full server operator (OP) privileges, bypassing normal permission   |
|   restrictions and allowing administrative commands.                         |
|                                                                              |
| Undo path (mod policy):                                                      |
|   Run /deop Steve to revoke operator privileges.                             |
|                                                                              |
| [!] This conversation used web content; the command may have been            |
|     influenced by it.                                         <-- if tainted |
|                                                                              |
| AI summary (unverified): Grant OP to Steve for building assistance.          |
+------------------------------------------------------------------------------+
| Type "confirm" to execute, or "cancel" to abort. (Nothing preselected.)      |
+==============================================================================+
```

- **When Server-Wide Tier 3 Confirmation Switch Is Disabled (`3.2` rule 11):** The `HIGH IMPACT WARNING` header, mod-owned rationale, and undo path are **still rendered** on both confirmation previews (in `ask`/tainted/unmatched `accept` mode) and auto-executed result blocks.

#### Mod-Owned Static Tier 3 Rationale & Undo Catalog (`3.2` Rule 6)
All explanations below are owned by `mc-ai-admin-cli` (never generated by the LLM):

| Command / Rule Key | Mod-Owned Rationale | Mod-Owned Undo Path |
| :--- | :--- | :--- |
| `stop` | Immediately shuts down the Minecraft server and disconnects all online players. | Restart the server container from the host (`make local-up` / `cd deploy/prod && make up`). |
| `op` | Grants full server operator (OP) privileges, bypassing normal permission limits. | Run `/deop <player>` to revoke operator status. |
| `deop` | Revokes server operator (OP) privileges from the target player(s). | Run `/op <player>` to restore operator status. |
| `ban` | Permanently blocks the player account from joining the server. | Run `/pardon <player>` to unban the player. |
| `pardon` | Removes an existing player ban, allowing the account to rejoin. | Run `/ban <player> [reason]` to reinstate the ban. |
| `whitelist off` | Disables whitelist enforcement, allowing non-whitelisted players to join. | Run `/whitelist on` to re-enable whitelist enforcement. |
| `save-off` | Disables automatic world saving; subsequent changes may be lost on crash. | Run `/save-on` followed by `/save-all`. |
| `reload` | Reloads all datapacks and loot/recipe tables live; may cause lag spikes or mod side effects. | No automatic undo; fix broken datapacks and run `/reload` again or restart if unstable. |
| `function` / `schedule function` | Executes an arbitrary datapack function containing multiple unchecked commands. | No automatic undo; inspect the datapack function and revert affected world state manually. |
| `command_block_or_nbt` | Places/summons command blocks or writes `run_command` / extreme NBT data that can execute commands or destabilize clients. | Remove the placed block/entity or clear the item from the target inventory. |
| `mass_selector_escalation` | Selector (`@a`, `@e`, or high target count) affects multiple players or a large number of entities at once. | No automatic undo for destroyed entities/blocks; restore from backup if unintended. |
| `ccl killall` *(Spike 5)* | Removes entities across loaded chunks without a Brigadier target selector. | No automatic undo; killed entities cannot be restored without a backup. |
| `lp_privileged` | Modifies wildcard permissions (`*`, `luckperms.*`, `mcaiadmin.*`), group hierarchy (`parent`), bulk operations, or privileged groups (`default`, `owner`, `admin`). | Inspect `/lp log recent` and revert the specific node or group change via `/lp`. |
| `gamerule` | Changes a world-wide gameplay rule affecting all players and chunks. | Run `/gamerule <rule> <previous_value>` to restore the prior setting. |
| `difficulty` | Changes server-wide combat and mob spawning difficulty (Peaceful despawns hostile mobs). | Run `/difficulty <previous_value>` (despawned mobs are not restored). |
| `kick` | Immediately disconnects the target player(s) from the server. | No undo required; the player may reconnect immediately. |
| `execute_chain` | Wraps a command in `/execute` modifiers (`as`, `at`, `in`, `if`, `store`, `summon`, etc.) whose runtime blast radius cannot be fully predicted statically. | Depends on the inner command; review the inner command's undo path or restore from backup. |
| `unclassified` *(Default)* | **UNCLASSIFIED: impact unknown.** This command is not in the server's Tier 1 or Tier 2 allowlist, so its blast radius is unknown. | No automatic undo; verify the command's effect before confirming. |

### 4.4 Target-Shifted Re-Confirmation Message (NFR `3.2` Rule 2)
When execution-time re-resolution detects that the resolved target count crossed an escalation threshold or the resolved set of player UUIDs changed since preview, the mod **aborts execution**, cancels the old plan, and displays a new confirmation block (promoted to standalone Tier 3 if an escalation threshold was crossed):

```text
+==============================================================================+
| [!] TARGETS CHANGED — EXECUTION ABORTED            New Plan ID: p-8423       |
+------------------------------------------------------------------------------+
| Targets changed between preview and execution for:                           |
|   /teleport @a[distance=..15] 0 100 0                                         |
|                                                                              |
|   Preview targets: Players (1): Alex                                         |
|   Current targets: Players (2): Alex, Steve                                  |
|                                                                              |
| Previous plan (p-8421) was cancelled. Review the updated plan below to       |
| confirm with the new targets.                                                |
+==============================================================================+
```

### 4.5 Denied Command & Chunked Resume Error Copy
- **Denied command (`deny` list — e.g. `ban-ip`, `ipban`, `tempipban`, `unipban`, `pardon-ip`, `sudo`, `restart`, `ai`):**
  ```text
  [BLOCKED BY SERVER POLICY] Command "/ban-ip Steve" is denied by server policy
  and cannot be executed via /ai. (Reason: IP bans are disabled in v1 because
  connections traverse a shared NAT/WireGuard gateway; use /ban <player> instead.)
  ```
- **Chunked `/resume` failures (Spike 6 Check 8 — always in-CLI, never disconnects player):**
  - Oversized (`> 1 MB`): `[RESUME FAILED] Transcript exceeds the 1 MB maximum size limit. Start a new conversation with /new.`
  - Corrupted gzip / malformed JSON: `[RESUME FAILED] Local transcript file is corrupted and cannot be read.`
  - Invalid HMAC / broken hash chain: `[RESUME FAILED] Transcript signature verification failed (file was modified or signed with a different server key). It remains view-only via /list.`
  - Wrong owner / environment: `[RESUME FAILED] Transcript belongs to a different admin or server environment and cannot be resumed here.`
  - Assembly timeout (`10–15 s`): `[RESUME FAILED] Transcript upload timed out. Please try /resume again.`
  - Cooldown / concurrent upload: `[RESUME FAILED] A resume upload is already in progress or cooling down. Wait a few seconds and retry.`
  - Model context window exceeded (`422` from sidecar): `[RESUME FAILED] This conversation exceeds the model's context window. Start a fresh conversation with /new.`

---

## 5. Client-Side Transcript Storage Path & File Format (`#77` / FRD-1, K14)

### 5.1 Directory Layout (Under Minecraft Client Game Directory)
All client-side files live under `<gameDir>` (e.g. `.../.minecraft/` or Modrinth profile folder) and are **never synced by ModSync**:

```text
<gameDir>/
├── config/
│   └── mcterminalui-client.toml               # mc-terminal-ui presentation prefs (prompt style, width, status bar, scroll)
└── mcaiadmin/
    ├── client-settings.json                   # mc-ai-admin-cli prefs (start_mode, mode_key, retention_days=90)
    └── transcripts/
        └── <server_key>/                      # sanitized host_port or server-issued env slug (e.g., local, prod)
            └── <conversation_id>.json         # plain UTF-8 JSON, one file per conversation
```

- **Security Note (`K14`):** Transcript files are unencrypted plain JSON readable by anyone with local OS access to the admin's machine. All turns are A2-scrubbed by the server before being sent to the client, and ephemeral `{ip:N}` handles never resolve after resume.

### 5.2 Transcript JSON Schema Overview (`schema_version = 1`)
Each turn is signed server-side with HMAC-SHA256 (`TranscriptSigner`, verified in Spike 6 Check 8) using an environment-specific server key (`key_id` supports graceful key rotation; losing the key degrades older transcripts to `[VIEW-ONLY]`):

```json
{
  "schema_version": 1,
  "key_id": "prod-2026-12",
  "conversation_id": "a7f3c912-4b6e-4c12-9d01-8f2a1b3c4d5e",
  "admin_uuid": "11111111-2222-3333-4444-555555555555",
  "environment": "prod",
  "created_at": "2026-12-17T20:15:00Z",
  "last_activity_at": "2026-12-17T20:28:42Z",
  "title": "Why is TPS dropping near spawn?",
  "web_tainted": true,
  "web_disabled": false,
  "grounding_queries": ["Minecraft Forge 1.20.1 entity lag"],
  "grounding_sources": [
    {
      "title": "minecraftforge.net",
      "uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/..."
    }
  ],
  "turns": [
    {
      "turn_index": 0,
      "role": "user",
      "timestamp": "2026-12-17T20:15:00Z",
      "content": "Why is TPS dropping near spawn?",
      "web_tainted": false,
      "web_disabled": false,
      "prev_hash": "GENESIS",
      "turn_hash": "<sha256-hex>",
      "hmac_sha256": "<hmac-sha256-hex>"
    }
  ]
}
```

- **Signed Canonical Fields per Turn:** `schema_version | key_id | conversation_id | admin_uuid | environment | turn_index | role | web_tainted | web_disabled | prev_hash | content` → `turn_hash = SHA-256(canonical)`, `hmac_sha256 = HMAC-SHA256(key, canonical + "|" + turn_hash)`.
- **Invariants Verified on `/resume`:** Sequential `turn_index`, unbroken `prev_hash` chain from `"GENESIS"`, monotonic sticky `web_tainted` (once `true`, cannot revert to `false`), matching `admin_uuid`, matching `environment`, known `key_id`, and constant-time HMAC equality on every turn.

---

## 6. Built-In & Mod-Side Tool Catalogue, Schemas & Bridge Protocol (`#78` / FRD-2)

*Pending — to be authored under `#78`.*

---

## 7. Confirmed Defaults, Budgets & Operator Config Ownership (`#79` / FRD-3)

*Pending — to be authored under `#79`.*
