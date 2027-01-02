# coscribe -- Architecture

This file records *why* coscribe is built the way it is. How each piece was
verified, and the bugs found on the way, live elsewhere:
`docs/decisions/` (the load-bearing decisions, one short record each),
`docs/log/` (what shipped; `docs/plan.md` holds what is open, and the full old history is
in `docs/history/`),
`office-agent/PPTX_DESIGN.md` (presentation decisions) and
`office-agent/src/coscribe/runtime_lg/README.md` (the runtime's history).

## What it is

A local agent for office work, for people who don't write code: read and
write their files, produce Word/Excel/PowerPoint/PDF, use the web and their
tools, and repeat work on a schedule. It needs only a model API key.

- **Users first, not developers.** A feature has to be something an office
  user would use. Developer conveniences (a git/GitHub connector, once
  shipped) were removed for that reason.
- **Own the skeleton, borrow the capabilities.** The runtime, approvals,
  persistence and UI are coscribe's; specific services (mail, calendars,
  SaaS tools) come in through MCP, Skills and connectors rather than code
  written here. Office documents and the browser are the deliberate
  exceptions (see Scope). A new general capability is looked for
  upstream before it is written here (decision 0111).
- **Ideas from Claude Code, rebuilt in Python.** Task tracking, Plan mode,
  Skills, Hooks and isolated sub-agents follow its design; nothing is ported.

## Shape of the system

- **Shells.** The desktop app (`office-agent-desktop/`, Electron) starts
  `coscribe-web` as a local sidecar and shows the same web UI; Electron was
  chosen so the browser panel can be embedded natively. There is also a CLI
  (`coscribe`).
- **Server.** FastAPI; a WebSocket per conversation carries the turn
  (streamed text, tool calls, approvals, questions, usage).
- **Frontend.** React + TypeScript (`office-agent/frontend/`), built into
  `src/coscribe/web/static/`. Each folder of `src/components/` is a feature, a component in
  `components.toml`, and the rest of the app uses it only through its `index.ts`
  (`scripts/ratchet.py` counts any other import).
- **Runtime.** `coscribe.runtime_lg`, on LangChain/LangGraph: one
  coordinator agent per conversation with ~130 built-in tools, plus
  middleware for approvals, tool deferral, auto-compaction (with older
  tool results cleared from each request from half that size), and notes
  the user adds mid-turn. It replaced a
  hand-written runtime whose own provider adapters kept producing bugs.
- **Models.** Anthropic, OpenAI and Gemini directly. Custom providers support
  OpenAI-compatible Chat Completions, Responses and versioned Azure OpenAI
  deployments, with optional extra request headers. Settings › Providers offers
  presets for the common ones (DeepSeek, Kimi, GLM, Qwen, OpenRouter, local
  runners and more, `web/provider_catalog.py`). The web context-window indicator uses bundled
  model metadata and a conservative estimate when needed, so it can render offline.
- **Persistence.** Plain files under `state_dir` (JSON records, previews,
  tasks, memory). Chat, scheduled and workflow messages live in one append-only JSONL
  file per thread. SQLite publishes the line references with each checkpoint and holds
  pending writes and approvals ([decision 0096](docs/decisions/0096-chat-messages.md)).
  A chat request keeps its own checkpoint identity through compaction and approval.
  Its children inherit that identity. After approval, a tool receipt is specific to
  the chat, request, model reply, tool call ID, tool name and arguments.
  Ordinary saves may keep private earlier bytes in file-history.sqlite. Their
  recorded digest is checked, but the current publisher cannot demonstrate which
  bytes it displaced. No platform receives a stronger grade. Deleting the chat
  clears its records after outstanding file work and retention are settled.
  No database server. JSON records go through `coscribe/state_files.py`: one that can't be read is
  never written over, and a damaged one is kept beside the new one.
- **Two modes in the nav rail.** Chat, and Scheduled (tasks and workflows); the sidebar also
  opens the Artifacts page and, from "View all", the Sessions page of every conversation.
- **Workspaces.** A workspace is a folder the person picks (decision 0048): its conversations and
  tasks reach that folder, the Allowed folders it picks (decision 0053), and the sites and
  secrets it is given; each of its sites has a browser level (decision 0050). The code and the
  API still call it an environment.
- **Artifacts.** What coscribe makes from a source it owns opens in a panel beside the
  conversation and is listed on the Artifacts page: a Doc (a markdown document), Slides (a deck
  of SVG pages and HTML sections), a Design (a canvas of HTML artboards) and a Dashboard (a page
  and its datasets). A Word, Excel or PowerPoint file the person brings is shown, not owned
  (decisions 0015, 0025, 0027).
  An imported presentation keeps its OOXML as the source. The Slides panel can patch supported
  native objects under a package revision check (decision 0072).
- **Package layers**, top to bottom: `cli`, `web`, `conversation`, `coordinator | runtime_lg`,
  `workflows | code_runtime`, `tools`, `runtime | config | needs_permission | workflow_spec`,
  `tool_titles`. A package imports only from below; the rule is checked in CI (`lint-imports`).
- **Office engines** in `office-agent/packages/` import neither the app nor a transport.
  The app and the `coscribe-mcp` adapter share all five: `coscribe-pdf` reads PDFs;
  `coscribe-pptx`, also a command of its own, does page discovery, compilation, slide checks and
  the build manifest. Its wheel also carries `coscribe_ooxml`, the standalone schema checks used by Word and PowerPoint.
  [`coscribe-docx`](office-agent/packages/coscribe-docx/README.md) and
  [`coscribe-xlsx`](office-agent/packages/coscribe-xlsx/README.md) inspect and compare files.
  They also verify copies after edits to Word paragraphs, native Word form
  fields or existing Excel inputs.
  The Excel engine checks formula results and chart points against the changed inputs.
  `coscribe-dashboard`, also a command of its own, reads a page's
  companion data and renders its HTML with embedded datasets, source details and optional d3.
  The guides in `plugins/` explain how other agents use the tools exposed through MCP.
  The app handles folder grants, keeps history and runs the editor
  ([decision 0069](docs/decisions/0069-office-engines-are-packages-the-app-and-plugins-share.md)).

## Key decisions

### One coordinator, not a team of specialists

Specialist behavior comes from Skills and from delegation, not from a
standing roster of agents.

- **Planning** is the coordinator's own task list (`TaskCreate`/`update`)
  plus Plan mode, where it can only read until the user approves a plan; a
  large task outside Plan mode is also put to the user as a plan first, and the
  model can turn Plan mode on itself (`EnterPlanMode`). A
  turn that worked on the list and stops with tasks open gets them back once.
  A turn that wrote a Word, Excel, PowerPoint or PDF file for a request of many
  parts gets the request and what the saved file holds back once, to compare.
  A read repeated in a turn gets a note on its result.
- **Reflection** needs someone who didn't do the work: `ReviewWork` runs a
  fresh reviewer with read-only tools, the rendered pages, and a log of what
  the work's scripts and reads actually returned, so a figure that nothing
  produced stands out. The model decides when to use it, since forcing it
  would double the cost of a three-line memo. `CheckDocument` checks a
  finished file without a model, and both report findings by page, slide,
  cell or part, so the chat can open the file at each one.
- **Delegation**: `Agent` runs a sub-agent in its own context with a
  chosen tool set and a step budget; background ones report back when done.
- **Every unattended loop is bounded.** A reply in a conversation has no cap on
  its model calls: the person watching stops one that runs on, as in Claude Code
  and Codex (`COSCRIBE_MAX_TURNS` can still set one). A scheduled task's run,
  which nobody watches, stops at the task's own number of steps; sub-agents and
  the reviewer have their own budgets, and each file gets one review per turn and
  one re-check, only after a review that found an error. A deck built from pages
  is looked at once (its previews nine to a sheet) and then delivered, with no
  `ReviewWork`.

### Approvals, and a sandbox where it holds

Every tool, built-in or MCP, carries a risk tier, and the tier, not where
the tool came from, decides whether it is gated:

- `READ` -- no side effects (reading files, web search);
- `WRITE_LOCAL` -- changes on this machine;
- `EXEC` -- runs code;
- `EXTERNAL` -- reaches other services (connectors, downloads).

The user picks a permission mode per conversation: Manual, Accept Edits,
Plan, or Auto, where a reviewer model decides on gated calls by fixed office rules
in two stages (decision 0066) and hands the unclear ones to the user; Bypass, a fifth mode offered only while Settings allows
it, approves every gated call. In every mode hooks, the workspace's deny and ask
rules and the sandbox still hold, and a card can allow similar calls (a command's
program, another tool's name) for the rest of the conversation (decision 0062).
Scheduled runs have their own approval tiers. A workflow's steps meet the same hooks,
script policy and workspace rules, whatever saving them allowed (decision 0103).
A workspace rule on `Read` holds in the file tools themselves (decision 0106).
Every decision goes to an audit log, and Hooks (`PreToolUse`,
`PostToolUse`, `SessionStart`/`End`, `UserPromptSubmit`, compaction and
interrupt events) let a user add their own checks. How each turn went (its model
calls, tokens and failed tools, never its words) is kept in a file on the machine
(decision 0045); one failed turn leaves it only as a file the person saves from the
conversation's menu (decision 0052), and a problem with the app itself only as a report
they read and save, which copies no text from a log or an error (decision 0102).

Scripts (`RunPython`, `RunNode`, background scripts and
commands) are approved like any other action, and on Windows they also run in
an AppContainer when the machine passed coscribe's self-test (decision 0021):
they reach only the conversation's folders (read only, or read and write without
delete) and what their interpreter needs, and their children inherit
that. The server stages scripts, wrappers and guard configuration under
`script-inputs` with read access limited to the folder for that run. Only temporary files and
output receipts go under the writable `script-scratch` (decision 0056).
To let a script read another place, the person adds it as a read-only folder. coscribe's own process and its
trusted tools stay outside. In isolation a script without an edit target can create files but
opens existing workspace Word, Excel, PowerPoint and PDF files read-only. To edit one, the call
names its `path` and `scope`: the script works offline on a private copy, and the host checks
the requested values and the rest of the file before it publishes the copy (decision 0084). Where the self-test failed, scripts are refused
unless the person lets that one conversation run them without isolation
(audited). Then, and off Windows, only a folder guard
remains (Codex's code module runs no commands); it refuses writes outside the folders and is not a security boundary.
A command line (`RunCommandInBackground`) runs in Codex's Windows sandbox once the person set it
up in Settings › Capabilities (decision 0022): it writes only the conversation's folders and is
offline unless the workspace's network is Full. It can't read the person's private folders
(Documents, Desktop, Downloads, AppData and the like, and another drive's `Users` folder) unless
the person turns that off, but it still reads the rest of another drive and Windows' own folders,
so an online command is approved by the person. Without it, a command runs as the user only after a second
confirmation, and the person approves every one. In Auto mode such a command goes to the
reviewer instead (unless it only reads, or would wreck the computer and is refused: decision 0065), and Bypass mode, which Settings must allow, runs it without asking (decision 0062). The UI and docs say which one holds. No
import allow/deny lists: they are easy to bypass and only look like safety.

### Office formats are built in, not MCP

The MCP servers for docx/xlsx/pptx/pdf were small personal projects; running
one means an unaudited process reading and writing the user's files. The
built-in tools use maintained libraries (`python-docx`, `openpyxl`,
`python-pptx`, `pdfplumber`, `pypdf`, `reportlab`) and keep each feature narrow
enough to be reliable:

- Native, editable charts only through the libraries' own chart APIs
  (a docx chart reuses python-pptx's chart part).
- Formula values are computed in-process by IronCalc and written into the
  workbook, so a viewer that does not calculate still sees them;
  dynamic-array functions (`FILTER`, `SORT`, ...) are refused.
- Where OOXML is written by hand (tracked changes, comments, transitions,
  animations, background images), the tests convert the result with
  LibreOffice to prove it opens.
- Every write renders a preview image, so the model and the reviewer see
  the page, not a description of it.

Nothing depends on LibreOffice (decisions 0012, 0026): a PDF and a deck built
from SVG pages are drawn without any office program, and other Word, Excel and
PowerPoint files are drawn and converted by the Microsoft Office or WPS the
user has, through COM. LibreOffice is an optional engine, found on the machine
or installed when the person asks, never bundled; without any of them, previews
and conversion are skipped with a reason, never the write itself. The app's
read-only Excel preview needs none of them: the server reads the sheet with
`openpyxl` (`web/spreadsheet_preview.py`). One edit also goes through the
installed Word: a gallery design the person names (a cover page, header, footer,
page number, text box or watermark) is Word's own building block, so Word inserts
it into a copy of the file (decision 0068); without Word nothing is inserted.

### Editing a shared document

Two conversations can read the same workbook and prepare different edits. Checking the
version before either writer takes the file lock leaves room for a stale overwrite.
[Decision 0076](docs/decisions/0076-document-commits.md) requires each controlled writer
to compare the revision its own edit used under the final reservation. The format engine
validates a candidate. The host supplies current authority. The document layer coordinates
files, companions and recovery. The user's unacknowledged edits stay with their draft.

Single-file writers now share `SingleFileCommit` (`tools/_document_commit.py`). Under
[decision 0084](docs/decisions/0084-verified-office-edits.md) the Excel, Word, PowerPoint and PDF
tools and scoped RunPython and RunNode edits stage a private candidate, compare it with the
original object by object and field by field, and refuse to publish a collateral change among
the fields the format engine models. What it cannot model is listed as unverified in the
receipt, not checked: a PDF edit can publish with page order or other running-text content
unverified. The tool result carries the receipt. The Slides panel binds
its staged pages to the deck and returns receipts too. A receipt lasts for the call: only the
one approved PDF insertion (decision 0074) can reconcile an interrupted save after a restart.
The Doc editor checks blocks and a file version. Their remaining limits and the order for
bringing them together are in the [document lifecycle](docs/document-lifecycle.md).

### Repeated work becomes fixed steps; autonomy is chosen per step

Day to day, the user just asks and the coordinator plans and acts. Work that
repeats becomes a scheduled task, a workflow compiled into a LangGraph
`StateGraph` (branches, loops, approvals as interrupts, resumable from
checkpoints). A run can also pause for values a person fills in or for a time
or a file, holding only its checkpoint until the poller wakes it (0033). A task
remembers what its last finished run kept, and starts on the clock, every few minutes or when a
file arrives in a folder; a run with nothing to do ends quietly (0034). A step can run another
task as a run of its own, and every save keeps a version a person can compare and restore (0035).
For a task with one approval followed by a single fixed PDF insertion, the run binds the decision
to the action and file revisions. After an interruption the [single-file commit](office-agent/src/coscribe/tools/_document_commit.py)
checks the saved digest on disk and asks the PDF adapter to verify the page count before the
run can report success (0074, 0076).
A step can run lanes of steps at the same time, each a run of its own, and go on once all have
ended (0036). Decision 0028 (built in phases from #719) replaces
the two kinds below with one: each step chooses its autonomy, and a run follows
the saved steps, except that at proactive or above a step nothing recovers may
get a few steps the run adds, each that does more than read asked first (0042). A run whose
models use more tokens than an agent step's share, or than its task's runs used, waits for a
person to let it go on; nobody sets a number (0043).

- **L0 fixed** (tool, script, check) and **L1** one model call with no tools:
  fast, repeatable, cheap. Until 0028 is built these are the only kinds a
  fixed workflow has.
- **L2 a bounded agent**: a tool allowlist and declared folders and sites
  (what the person consents to when saving), caps, an output schema, a check
  after it. **L3** an agent with the workspace's tools, under the task's
  approval mode, that may hand parts of its task to a few sub-agents held to
  the step's rules, which never wait for a person (0051). **L4** the whole task as one agent: today's prompt task,
  written instructions a fresh assistant works out each run.

The AI drafts a workflow from a conversation, picking the lowest level that
works, and test-runs it before the user saves it. A failure climbs one
capped layer at a time: the step's own failure setting (try again, skip it,
or run other steps in its place; decision 0032), then the
investigation of the run in a new conversation (which exists now), then the
repair comes back as a fixed branch and a test case for the user to save, so
a workflow hardens as it runs. The code module never runs inside a workflow
(0005). `workflows` imports no agent runtime: an agent step runs through a
runner `conversation` injects. Every call goes through the approval layer.
LangGraph remains the default. With `COSCRIBE_WORKFLOW_AGENT_EXECUTOR=python`,
[new scheduled L2 read steps](docs/office-runtime.md#scheduled-read-steps)
with a summary or typed output can use the Python loop. The enclosing workflow keeps its graph. A bounded step waits for calls beyond its declared tools,
folders and sites. One exception is an exact workspace text report explicitly
allowed in the saved task's settings (#1106). The runner rechecks that grant on
each write. A high or full step runs under the task's approval mode. The step editor edits workflows; a read-only canvas
shows them; there is no general editable graph canvas.

The [Office job design](docs/office-runtime.md) (0077) extends the PDF example to a
versioned approval, one owner across attempts and a verified result per operation.
A [validation plan](docs/office-runtime-validation.md) separates current behavior from
acceptance tests for each migration. The existing graph still drives scheduled work.

The person sets one switch per task instead of watching each step's level
(decision 0030): fixed, self-healing, proactive or autonomous, a
ceiling that saving enforces on the steps. A finished run has a report: what was
done and what wasn't, what an agent decided itself, which steps that can't be
undone ran, what was healed, and what the agents used. At self-healing and above, a browser
step that fails is done by a bounded agent on the page as it is now, which may first fill a
field the page now requires or press the form's Next. It can enter only values the run has (the
item, the step's arguments), and healing a step that can't be undone, or resending one the page
refused, waits for a person. A heal fixes only its run: the report offers the saved arguments
it changed as a fix the person saves into the task, and a heal that changed more is drafted as a
revision in a conversation, as a failed run's investigation is.

A conversation can also pause itself and resume later (`WaitUntil`,
`WaitForEvent`), which is separate from scheduled tasks: a wake belongs to
one conversation, a task is a global record that starts its own. A background
script, command or sub-agent needs no wake: its end comes back to its conversation
as a turn of its own (`conversation/subagents.py`).

### Code is a second runtime, not a node in the first

Programming work goes to Codex (`openai/codex`, Apache-2.0) run as an
external process over its app-server JSON-RPC protocol (`code_runtime/`),
rather than to a coding graph rebuilt inside `runtime_lg`. It is the chat's
assistant, not a mode of its own: the chat hands it a task (`DelegateToCode`)
that runs as a sub-agent, so code ability comes to the conversation instead
of a second place to work in. It is optional and off by default: the pinned
binary is downloaded on first use, not bundled. Its commands and file
changes come back through coscribe's approvals, as synthetic gated tools;
its commands run only where the command sandbox is set up and are refused
elsewhere, except plain reads of its own folder.
Workflows never use it: a workflow's agent step (0028) never gets the code module.

### Cost is part of the design

- **Prompt caching works by prefix**, so nothing that differs between
  conversations goes into the system prompt: folders and the global instructions
  are a note on the user's message, sent again only when they change.
- The tool list is fixed for the whole conversation: most tools start
  hidden, `ToolSearch` returns the ones the model asks for with their
  parameters, and it runs them through `UseTool`, so finding a tool never
  changes the cached prefix. `RunPython` and `Skill` are in the fixed core
  list when available, without changing their approval or execution rules
  (0001). The first read of a Word, Excel or PowerPoint file
  also brings the parameters of that format's usual edit tools. A stopped
  Chat Completions reply with strongly unexplained output accounting may
  temporarily declare just the latest fully searched tools on its one
  model-only retry (0001); the ordinary request list is unchanged.
- Provider quirks that break the cache are handled per provider (DeepSeek
  needs its reasoning sent back; there, all built-in tools are bound up
  front instead of discovered).
- Usage is reported per turn in the UI.

### Built in where an integration would be worse

- **Web search** checks the current network rules and the live paid-search setting.
  When enabled, it tries the selected model's eligible direct search API
  (`runtime/models/web_search.json`). Only a confirmed account for the originating turn
  can pay. Unbound tools, ineligible connections, errors and empty results use the free
  engines (`ddgs`). WebFetch retains its separate page-reading fallback.
- **Images**: DuckDuckGo image search, whose rights the user is told to check,
  and a search of licensed photo libraries for pictures that may be used.
- **Browser** (desktop only): tabs in an Electron `WebContentsView` driven
  over the DevTools protocol, so the AI uses the user's own logins and works
  where the user can watch. Each site has a level in the conversation's
  workspace (decision 0050): used without asking, kept out of the browser,
  or asked about the first time. Saved workflows name elements by
  description, not one-off refs; where a page names nothing (a canvas, a
  chart) the AI looks at it as a picture and clicks by position. Downloads
  land in the workspace.
- **Secrets**. New and changed built-in provider keys and proxy passwords use
  fresh verified OS keychain entries. Each `.env` keeps its own references.
  Existing values stay readable and removing a binding preserves shared entries.
  Custom provider keys, connector tokens and `mcp.json` values use the keychain
  when available and an owner-only file otherwise. *Global
  secrets* a user gives a conversation are keychain-only and are used through
  `HttpRequest` placeholders, bound to hosts; the model cannot see a value
  ([decision 0003](docs/decisions/0003-secrets-promise.md)). A secret with a
  user name is a saved login, which `Type` types into its own site's
  sign-in page ([decision 0064](docs/decisions/0064-a-saved-login-is-typed-into-its-own-site.md)).

### Extension points

- **MCP**: the `mcpServers` format Claude Desktop and Claude Code use; a
  "connector" is a pre-filled MCP configuration. The curated list holds only
  hosted servers the user signs in to in their own browser (MCP's OAuth,
  dynamic client registration): nothing to install, no app to register, no
  company IT step, so each works wherever the service itself can be opened.
  A service that refuses to register clients (HubSpot, Google Workspace) gets a
  guided one-time setup with an app the user registers
  ([decision 0004](docs/decisions/0004-connectors-sign-in-once-in-the-browser.md)).
  A conversation that needs a service it can't reach offers a catalog connector on a card in
  the chat; the card opens that connector's page in Settings, and once it is connected the
  conversation carries on ([decision 0046](docs/decisions/0046-a-conversation-offers-a-connector-the-person-connects.md)).
- **Skills**: `SKILL.md` folders loaded on demand. The built-in ones (Slides, PPTX Pages,
  PowerPoint editing, Excel, Word, Docs, Design, Dashboard, markdown, Skill Creator and
  `pdf-forms`) live in `src/coscribe/builtin_skills/`. The built-in PDF plugin mirrors
  [plugins/pdf](plugins/pdf) and adds only form filling. Anthropic's `pdf` skill is a separate
  marketplace choice. Users add their own skills in `skills_dir`. A folder there may also be
  a plugin with a Claude, Codex or root manifest. A recognised Agent Plugins schema uses
  its fixed locations. Settings, tools and slash commands share a qualified lookup
  (`plugin:skill`). An unambiguous short name still works ([decision 0058](docs/decisions/0058-a-plugin-is-a-folder-in-the-claude-and-codex-format.md)).
  A plugin also comes whole from a GitHub repository's `marketplace.json` added as a source
  (`tools/plugin_sources.py`), and goes out as a `.zip`. Settings → Plugins can show a
  declaration and link to a matching connector. Installation never starts that service
  or grants access. Browser stays available and uses workspace site grants.
  Only a built-in plugin can bring a tool of the app (PPTX Pages brings its build tool); switched
  off, that tool is left out of what the model can search for, or refuses where every tool is
  bound, so the tool list keeps its shape (`conversation/capability_guard.py`).
- **Hooks**: scripts on lifecycle events (above).
- **Global instructions**: one `MEMORY.md` the user edits in Settings, read into
  every conversation. The model cannot write to it: it can offer a line (`Remember`), and only
  the person's Save on that card writes it. A folder can keep its own notes and skills in
  `.coscribe/`, read into conversations there once the person accepted them (decision 0044).
  The same acceptance covers its `settings.json`, whose `deny`, `ask` and `allow` rules decide
  the calls that would ask (never allowing one that leaves the machine; while the folder
  waits to be accepted again, the `deny` and `ask` accepted before hold, decision 0108), and its `mcp.json`,
  whose connectors join only that folder's conversations and get none of the person's sign-ins
  or secrets (decision 0048).

## Scope

Not built, on purpose:

- Hand-written mail/calendar integrations (MCP covers them), OAuth
  infrastructure, OpenAPI-to-tool generation, A2A.
- A general workflow canvas.
- Managed (organization) permission policies and team features: coscribe is local and
  single-user. Its permission sources are the person's own settings and a workspace's accepted
  `.coscribe/settings.json`.
- Personas: memory and instructions cover the same need.

Known limit: schedules use the machine's time zone. The code module's Windows tests run on the
CI runner (`tests/test_windows_real.py`).
