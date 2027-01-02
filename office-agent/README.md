# Coscribe

[![Coscribe CI](https://github.com/OICWS/coscribe/actions/workflows/office-agent-ci.yml/badge.svg)](https://github.com/OICWS/coscribe/actions/workflows/office-agent-ci.yml)

Local, user-friendly agentic system for office work. Agent runtime and
model access go through [LangGraph](https://github.com/langchain-ai/langgraph)/
[LangChain](https://github.com/langchain-ai/langchain) (`runtime_lg/`) --
the project's original foundation, aisuite, is no longer a dependency. See `../ARCHITECTURE.md`
for the full design and `runtime_lg/README.md` for why/how that changed.

A single Coordinator agent with built-in file, document/spreadsheet/
presentation, task-tracking, Skill, and subagent-delegation tools, plus
optional MCP server tools and Hooks -- runnable from the CLI (`coscribe`)
or a full web UI (`coscribe-web`), with Claude Code's permission
modes -- Manual, Accept Edits, Plan, Auto and, once Settings allows it, Bypass -- switchable mid-session.

## Setup

```bash
cd office-agent
python3 -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install uv                     # or any other uv install
python scripts/install_locked.py --extra dev --extra web   # the versions in uv.lock, hash-checked
cp .env.example .env
# edit .env and set ANTHROPIC_API_KEY, OPENAI_API_KEY, or GEMINI_API_KEY; optionally
# COSCRIBE_DEFAULT_MODEL as "provider:model" (left empty, the key's provider picks one).
# The web UI also starts with neither; the first provider added in Settings > Providers
# becomes the default.
cd frontend && npm install && npm run build && cd ..
# ^ one-time (and after any frontend change) -- compiles into
# src/coscribe/web/static/, which coscribe-web serves and which is
# gitignored (a build artifact, not source) so a fresh checkout has none
# yet. Needed for coscribe-web; not needed for the CLI-only `coscribe`.
```

`pyproject.toml` keeps version ranges; `uv.lock` holds the exact versions CI tests and the
desktop sidecar ships. After changing a dependency or a range, run `uv lock` and commit
`uv.lock` with it: `scripts/install_locked.py` fails while the two disagree. Dependabot moves
the lock within the ranges once a week, in one pull request.

**In plain terms:** Coscribe talks to three model makers directly --
Anthropic (Claude), Google (Gemini), and OpenAI (GPT). Beyond those
three, it can also connect to any other service that offers an
"OpenAI-compatible" API -- a specific, common interface format that
vendors like DeepSeek, Kimi, and Zhipu GLM (and local model runners like
Ollama) choose to support, precisely so tools built for OpenAI work with
them with no changes. This is *not* "compatible with any one of the
three" -- it specifically means speaking OpenAI's own format; there's no
equivalent "Anthropic-compatible" or "Gemini-compatible" API that other
vendors offer today, so that's not a path into Coscribe the way
OpenAI-compatible is.

Supported model prefixes: `anthropic:`, `openai:`, `gemini:` (Gemini Developer
API — a plain API key from https://aistudio.google.com/apikey, not Vertex AI).
Every real conversation turn goes through `langchain-google-genai`/
`langchain-anthropic`/`langchain-openai` (published packages, not vendored
code) via runtime_lg's `resolve_chat_model`.

Any other OpenAI-compatible API (DeepSeek, Kimi/Moonshot, Zhipu GLM, or
anything else) can be added as a custom provider prefix -- see
[Custom LLM providers](#custom-llm-providers) below.

## Run

```bash
coscribe
```

This starts an interactive REPL backed by a real LLM call (per
`COSCRIBE_DEFAULT_MODEL` in `.env`). The Coordinator can list/read/search
files under `COSCRIBE_WORKSPACE_ROOT` (defaults to `./workspace`).

The built-in file/document/spreadsheet/presentation tools can also reach
specific directories outside the workspace, if you configure them. In the
web UI, Settings > Workspaces has an **Allowed folders** row (Manage) (a change applies without a
restart, and a chat that needs another folder asks on a card whose Allow adds it there and to
the conversation's workspace). A workspace reaches only the Allowed folders it picks (decision
0053), and a folder added in a workspace joins the list. You can add any number of directories,
each with its own access (read only, read and write, or read, write and delete) -- add one with **Add folder**,
backed by a small server-side folder picker (`/api/browse-dirs`), not the
browser's native file picker, which never exposes a selected folder's real
absolute path for security reasons; this sidesteps that by listing real
directories on your machine directly. This is useful for, say, letting the
Coordinator read a file a browser-automation MCP server just downloaded,
without first copying it into the workspace by hand.

A conversation can also have its own folders: **Add folder** under the
message box attaches any number of them, and they can be removed or added
between replies. The first is the main one (relative paths resolve there);
the agent can read and write in all of them. The first start asks for the
Default workspace's folder (offered: `Documents\Coscribe`, decision 0048); until
it is chosen, a conversation with none uses the Workspace Root.

**Update workspace** saves the definition for new chats. Existing chats keep
their working folder across restarts. Choose **Update available** to compare
the current and saved folders, then **Apply to current chat** between replies.
Removed permissions take effect immediately. Granting access again requires
applying the update. A running job keeps the folder it started in.

Under the hood this is still two `.env` variables --
`COSCRIBE_EXTRA_READABLE_DIRS` (read-only) and
`COSCRIBE_EXTRA_WRITABLE_DIRS` (read+write; a writable directory doesn't
need to also be listed as readable) -- each a comma-separated list of
absolute paths, e.g.
`COSCRIBE_EXTRA_WRITABLE_DIRS=/home/you/Downloads,/home/you/Documents`,
for when you'd rather edit `.env` directly than use the directories list.

A reply has no cap on its steps: you stop one that runs on. `COSCRIBE_MAX_TURNS`
(`.env`, unset by default) ends a conversation's turn with a note after that many model
calls. A scheduled task's run, which nobody watches, stops at the task's own number: 150
unless you change "Most steps" in the task's form (1 to 1000);
`Agent`/`ReviewWork` sub-agents have their own smaller budgets.

Settings › Capabilities also has "Create and edit files" and, under it, "Artifacts".
With the first off, coscribe's own tools write, change and delete nothing (a script or a
command you approve still can); with the second off, it makes no new Doc, design or
dashboard and answers in the conversation or writes an Office file. The tools stay in
the model's list; a refused call tells the model why.

Resume a conversation with `coscribe --thread <thread-id>`. To back up chat
history, fully quit Coscribe using **Quit** (**退出** in Chinese) in the desktop
tray if the desktop app is running; closing the window can leave it running.
Stop any other Coscribe CLI or web-server processes using the same state
directory. Once all of these processes, including the desktop backend, have
stopped, copy the entire `chats/` folder in the state directory. Keep
`runtime_lg_checkpoints.sqlite` and the per-thread `.jsonl` message files
together ([decision 0096](../docs/decisions/0096-chat-messages.md)).

For multi-step requests, the Coordinator can plan and track progress with
`TaskCreate`/`TaskUpdate`/`TaskList`. Each thread's task list is saved separately
in the state directory as `<thread-id>.tasks.json`.

Several commands are typed as a message mid-session (not startup flags). In
the web UI the "/" menu lists `/compact`, `/clear`, `/doctor`, `/fork`, `/init`, `/create-skill` and
the skills; the others below have a control of their own (the mode button,
Stop) but still work typed. During a reply a typed command waits in the box,
except `/stop`.

The permission modes follow Claude Code's
(code.claude.com/docs/en/permission-modes). One is on at a time; typing a
mode's command again returns to **Manual**, which asks before every
change, script or outside action. A new conversation starts in **Auto**,
as Claude Code does; change that under Settings > General > Default Mode
(`COSCRIBE_DEFAULT_PERMISSION_MODE`: `manual`, `accept-edits`, `plan` or
`auto`, applied to new conversations without a restart). A scheduled
task's run follows the task's own approval setting instead.

- `/accept-edits` -- Accept Edits: file edits in the conversation's folders
  (and other local changes: `WRITE_LOCAL` tools) run without asking; running
  code (`EXEC`) and acting outside this computer (`EXTERNAL`) still ask.
- `/plan` -- Plan: only read-only and task-tracking tools run; everything
  else is refused, no prompt. When the plan is ready the model calls
  `ExitPlanMode(plan)`, and the chat shows it with Claude Code's three
  choices: **Yes, and use auto mode**, **Yes, manually approve edits**
  (Manual), or **No, keep planning** with what to change. Approving leaves
  Plan mode. Outside Plan mode the model also asks for this review before a
  large task (many steps, many files, hard to undo). While a plan waits, the
  person can edit its task list in the Plan panel (untick, reword, reorder,
  add steps); on approval that list replaces the model's, and the result gives
  it back. The model can also turn Plan mode on itself before a large task
  (`EnterPlanMode`); the person turns it off from the mode pill.
- `/auto` -- Auto: a reviewer model (`runtime_lg/auto_review.py`, the
  side-job model `COSCRIBE_SIDE_MODEL` in `.env`, else the conversation's own model) decides each gated call in the user's place. It
  allows ordinary work in the conversation's folders and blocks what's hard
  to undo or leaves the computer -- running downloaded code, sending files
  or data out, deleting or overwriting files that were there before,
  acting in the user's accounts -- unless the user asked for that specific
  action; a stated boundary ("don't email anyone") blocks too. A blocked
  call is refused back to the model with the reason. After 3 blocks in a
  row or 20 in all, or when the reviewer gives no usable answer, the user
  is asked instead, with a note saying why; approving resumes Auto. With
  nobody watching (a self-wake turn), the reviewer still decides, and what
  would have been asked is refused instead. Hooks and exec-policy rules
  still come first, as in every mode. A file or document edit in the
  conversation's folders skips the reviewer, as in Accept Edits, unless it
  replaces a file the conversation didn't write or writes a script file. A
  command that only reads runs without the reviewer, and one that would wreck
  the computer is refused (`conversation/static_gate.py`, decision 0065); any
  other command line without the elevated sandbox, or with network, goes to
  the reviewer, told where it runs (decision 0062). The reviewer judges by
  fixed office rules in two stages (`runtime_lg/review_rules.py`), and an
  action that changes coscribe's own approval settings or moves credentials
  goes to the person on a card (decision 0066). A web read or search whose
  address carries what the conversation read from the person's files goes to
  the reviewer too (`conversation/provenance.py`, decision 0067). Deleting or
  moving a file the conversation didn't create asks the person, and no file
  tool removes the `~$` lock file of an open Office document (decision 0073).
- `/bypass` -- Bypass: every gated call runs without asking anyone, audited
  as `bypass`. Offered only while Settings › General's "Allow bypass
  permissions mode" is on (`COSCRIBE_ALLOW_BYPASS_MODE`, off by default);
  hooks, exec policy's forbidden rules, the workspace's deny and ask rules,
  a switched-off capability and the sandbox still hold. A card's "Allow
  similar in this chat" button is the narrower choice: it lets the same
  tool, or a command line with the same program, run without asking for the
  rest of the conversation.
- `/compact` -- request a summary of the current thread in a single note.
  A short thread or pending approval prevents compaction. If the history
  exceeds the model's context window or the summary is empty, the previous
  history stays in place. For overflow, try a model with a larger window.
  Coscribe also tries to summarize automatically when a turn's usage
  crosses `COSCRIBE_AUTO_COMPACT_THRESHOLD` of the model's context window
  (default 0.8). From half that size, older
  tool results (not the plan, skills or answers) are left out of what the
  model is sent, and the model calls the tool again if it needs one -- see
  [Scheduled / unattended runs](#scheduled--unattended-runs) below for why.
- `/clear` -- start fresh. In the web UI the conversation is archived (it
  stays under Sessions > Archived and can be restored) and a blank one opens
  in the same workspace. In the CLI it erases the thread's history in place
  (unlike `/compact`, which summarizes rather than discards), without
  touching the permission mode or memory/tasks/scheduled tasks.
- `/saveworkflow [name]` -- turn what this conversation just did into a
  reusable workflow. In the web UI this drafts a
  [workflow](#workflows----fixed-steps-instead-of-a-prompt) (fixed steps,
  not a prompt) for review before anything is saved; the name is
  optional. In the CLI the model still distills the conversation into a
  prompt-backed [scheduled task](#scheduled-tasks----a-real-product-level-scheduler)
  draft.
- `/stop` -- stop the current in-progress run (a runaway tool-calling loop,
  a task stuck retrying, or just a response you no longer need). In the
  web UI, this is also what the composer's send button turns into while a
  run is in flight -- click it (or type `/stop`) to cancel. Unlike the other
  commands here, it doesn't wait its turn behind whatever's currently
  running: it reaches into that run directly, denying any tool call it's
  currently waiting on approval for. The run ends with whatever partial
  progress it had already made; nothing already-executed is undone. Web UI
  only -- the CLI's REPL has no way to accept a `/stop` while it's blocked
  waiting on the current turn.
- `/doctor` -- check what coscribe needs on this computer: one short request
  to the default model at its configured effort where supported, Python and Node.js for
  scripts, Office conversion (Microsoft Office first, LibreOffice when there is none),
  Edge or Chrome, the script
  container's last self-test and the command sandbox. Web UI only; the results show as a card above the message box, problems first, each
  with its next step and, where the fix is in Settings, a link there. Nothing
  goes to the conversation. The card can also save a problem report: a file with versions, these
  results and where the code failed, which you read first (decision 0102).
- `/fork [name]` -- copy this conversation into a new one and open it; the original stays as
  it is. The copy keeps the task list, the environment (so the same folders) and the sidebar
  group, and is called "<title> (fork)" without a name. Both conversations work on the same files. Not during a reply or while an
  approval waits; what a `/compact` folded away stays with the original. Web UI only.
- `/init` -- have the Coordinator explore `COSCRIBE_WORKSPACE_ROOT` and
  write a project overview to `OVERVIEW.md` at its root (refreshing one that
  is already there), analogous to Claude Code's own `/init`.
- `/<skill-name>` -- invoke a loaded skill directly by its name (e.g.
  `/pdf-extract summarize report.pdf`), splicing its full instructions
  straight into that turn instead of relying on the model to notice it's
  relevant and call `Skill` itself. Anything typed after the name is
  passed along as the request. A `/word` that matches neither a built-in
  command nor a skill name is rejected locally with no LLM call, rather than
  sent through as plain text.

### Scheduled / unattended runs

The intended pattern for a repeating task: develop and validate it
interactively first (with the normal approval gate on risky tool calls),
then hand the *same thread* off to an external scheduler (cron, systemd
timer, ...) that re-invokes it on a schedule, reusing `--thread` so it
keeps its accumulated context across runs.

```bash
coscribe --thread nightly-report --accept-edits \
  --message "Build tonight's sales report from sales/today.xlsx."
```

(For most repeating tasks, the built-in [Scheduled
Tasks](#scheduled-tasks----a-real-product-level-scheduler) below is the
simpler route -- no cron entry, and each run gets its own conversation.)

- `--message`/`-m TEXT` -- send one message non-interactively and exit,
  instead of starting the REPL. Output is exactly the model's final reply
  (nothing else), and the exit code is nonzero if the call errored or hit
  the turn limit -- both meant for cron/systemd logs and alerting. Slash
  commands (`/plan`, `/init`, skill names, ...) are **not** interpreted in
  this mode; the text is sent to the agent as-is.
- `--accept-edits` -- start in accept-edits mode from the first turn.
  Without it, `-m` still works, but any tool call that needs approval will
  hang waiting on a prompt nothing unattended can ever answer -- combine
  the two for a real scheduled job.
- `COSCRIBE_AUTO_COMPACT_THRESHOLD` (`.env`, default `0.8`) -- since a
  thread reused by every scheduled run would otherwise grow forever with
  nobody present to type `/compact`, it's compacted automatically once a
  turn's token usage crosses this fraction of the model's context window.
  Set it above `1.0` to disable and rely on manual `/compact` only.

### Sleep and wake -- pausing a conversation instead of scheduling a new one

The pattern above works well for a task that runs on a fixed external
schedule. For a task where the *agent itself* decides when to check back
-- "wait until 9am tomorrow," "resume once something else tells you to"
-- the Coordinator has its own tools instead of you writing a second cron
entry per task. A background script, command or sub-agent needs none: its
end comes back to the conversation as a turn of its own.

- `WaitUntil(wake_at, reason)` / `Wait(seconds, reason)` -- pause
  this conversation and automatically resume it at a wall-clock time or
  after a delay.
- `WaitForEvent(event_key, reason)` / `SignalEvent(event_key, payload)`
  -- pause until a named event fires; `SignalEvent` is how another turn
  (this thread, another thread, or a future connector/webhook) fires it.
- `ListWakeUps()` / `CancelWakeUp(wake_id)` -- see or cancel this
  conversation's own pending sleep/wake requests.

Resuming needs *something* to periodically check whether a pending
sleep/wake is due and, if so, restart that thread with a synthetic
"scheduled wake-up reached" message. Two ways to get that:

- **Run `coscribe-web`.** While it's running, it checks for due wakes
  automatically every `COSCRIBE_WAKE_POLL_SECONDS` (`.env`, default `30`)
  -- nothing else to configure.
- **Schedule `coscribe --check-wakes`** via external cron/systemd (e.g.
  every 5 minutes) if you'd rather not keep the web server running. It
  checks every thread once, resumes whichever have a due wake, prints a
  one-line summary per thread it resumed, and exits -- the generic,
  agent-driven counterpart to hand-writing a fixed-time `--message` cron
  entry per scheduled task.

A tool call that needs approval during a wake-triggered turn is left
pending, same as an unattended `-m` run made without `--accept-edits` --
there's nobody there to answer it, so it waits durably until you next open
that thread. If a browser tab already has the thread open live when a
background poll resumes it, the reply is saved correctly but won't stream
into that open tab in real time -- you'll see it on the next reload or
reconnect, not pushed live (see `ARCHITECTURE.md` for why).

### Scheduled Tasks -- a real, product-level scheduler

Both patterns above still need *something*: an external cron entry, or a
conversation already open to call `WaitUntil`/`Wait` from. Scheduled
Tasks is the built-in alternative that needs neither -- a named,
independently-managed trigger that runs once at a future time, or daily/
weekly/monthly, entirely on its own.

A scheduled task is also what Coscribe calls a **workflow**: a name, a
standalone prompt describing the work, and a schedule -- hourly, daily,
weekdays, weekly, monthly, or "manual" (runs only when you click **Run
now**). There's no separate recording/replay format; the prompt *is* the
workflow. A task can also start when something new shows up in a connector:
it asks one read-only tool every few minutes, and each new item in the answer
starts one run with the item's fields as its inputs (decision 0039). Or it can start
when a program on this computer (a PowerShell script, a Power Automate flow) POSTs an event
to its own address on 127.0.0.1 with its key (decision 0040).

**Creating one starts in conversation.** Work the task out in chat first,
then ask for it to be saved. The
Coordinator calls `CreateScheduledTask`, which doesn't save anything by
itself -- it drafts the task, and the web UI shows a review card that
opens the task form prefilled with the model's draft: you edit any field,
then save or dismiss, and the model is told which. An unattended turn
(nobody to review) never creates a task. The Scheduled page's **New task**
menu has the same two routes: **Create with Coscribe** (a new chat,
prefilled to describe the task) or **Set up manually** (the blank form).

- `CreateScheduledTask(name, kind, at, prompt, weekday=None, day_of_month=None, start_date=None, model=None, approval_mode="manual")`
  -- drafts a task for review, as above. `kind` is `"manual"` / `"hourly"`
  / `"daily"` / `"weekdays"` / `"weekly"` / `"monthly"`; `at` is `"HH:MM"`.
  `weekday` (0=Monday..6=Sunday) is required for `"weekly"`,
  `day_of_month` for `"monthly"` (clamped to a short month's real last
  day). The CLI asks `y/N` in place of the review form.
- `ListScheduledTasks()` / `PauseScheduledTask(trigger_id)` /
  `ResumeScheduledTask(trigger_id)` / `DeleteScheduledTask(trigger_id)`
  -- manage every scheduled task, not just ones the current conversation
  created. Resuming recomputes the next run time from *now*, so a task
  paused for a week doesn't fire a backlog of missed runs.

**Every run is a fresh conversation** (`scheduled-<trigger_id>-<run_id>`),
never the thread the task was created from and never a previous run's --
so runs don't accumulate each other's context, and one run's mess can't
leak into the next. A run's conversation opens with a "Ran scheduled task"
card showing the exact instructions it got; the breadcrumb above it
switches between that task's runs. When a new run starts, the task prunes the
oldest finished runs and their conversations to keep up to 50 records. Running
and paused runs stay available even if that takes the count over 50. Stop any
running task or wait for it to finish before deleting it. Deleting the task
also deletes its run conversations.

**Notes carry memory between runs** (on by default; per task, "Remember
between runs" on the task page). Every run is shown the task's current
notes at the start of its prompt and asked to rewrite them before it
finishes, via `UpdateTaskNotes(notes)` -- a tool that only exists inside
a run's own conversation. Progress markers ("processed through row 480"),
what changed, pitfalls worth remembering. You can read and edit the notes
yourself on the task page (`GET`/`PUT /api/scheduled-tasks/{id}/notes`);
they're stored next to the task as `<trigger_id>.notes.md`, capped at 4000
characters.

**Run now** starts a manual run and returns immediately -- the browser
opens the run's conversation and streams it live while it runs in the
background; closing the tab doesn't stop it. A manual run never touches
the regular schedule (running a daily 9am task by hand at 2pm doesn't
skip tomorrow's 9am fire, and a paused task stays paused).

Firing shares the sleep/wake poll above -- `coscribe-web`'s background
poll (every `COSCRIBE_WAKE_POLL_SECONDS`) and `coscribe --check-wakes`
both check for due scheduled tasks in the same pass, no separate flag or
server to run. A due task's schedule advances when its run *starts*, so a
slow run is never started twice and a failed run isn't retried every poll
(its failure is on the run record). Due runs execute concurrently. Times
are the machine's own local wall-clock time -- Coscribe is single-user,
local-first software with no per-user timezone concept.

Each run ends with a status on its record: `completed`, `failed` (with
the error), `stopped`, or `needs_approval`. Each task's **Permissions**
decide which tool calls a run may make without asking anyone, by risk
tier (see `ARCHITECTURE.md`'s risk taxonomy):

| Permissions | `WRITE_LOCAL` (create/edit local files) | `EXEC` (run scripts) / `EXTERNAL` (MCP connectors, downloads) |
|---|---|---|
| Ask before every action (`"manual"`, default) | asks | asks |
| Automatically approve (`"auto"`) | approved | the reviewer decides |
| Never ask (`"skip"`) | approved | approved |

"The reviewer decides" is Auto mode's reviewer (decision 0062), weighing the call against the
task as saved: its prompt (not the notes runs wrote), or a high or full agent step's title and goal. What it blocks
is refused to the agent; a call it gives no answer on asks. "Never ask" holds only while
Settings › General's "Allow bypass permissions mode" is on; otherwise the task runs as
"Automatically approve".

"Asks" never blocks a run: the call parks durably in the run's
conversation, the run ends as `needs_approval`, and the approval is
offered the next time you open that run (or right away, if you're
already watching it). Resolving it finishes the run under the same
permissions and updates its record. Under every tier, your own blocking
rules still win: a PreToolUse hook veto, an exec-policy `forbidden`
rule or a workspace `deny` rule rejects the call, and a workspace `ask`
rule waits for you. A workflow's steps meet the same rules, though saving
one lets its steps run without asking (decision 0103). A `deny` or `ask` rule
on `Read` covers every file tool, not scripts, commands or connectors
(decision 0106). Every automatic approval is recorded in the audit
log (`approval_mode_auto` / `approval_mode_skip`, `auto_review` / `auto_review_block`). If Coscribe exits
mid-run, that run is marked `failed` on the next start.

In **Settings › Activity**, check which calls were approved or rejected and why.
The newest decisions appear first, with local times. Pick a chat to filter the
list, expand **Arguments** to inspect what was recorded or follow the chat title
to reopen the conversation. **Open the file** downloads the original
`audit.jsonl` from the state directory. It can contain private text and file paths.
Review it before sharing.

**Settings › Storage** lists every place Coscribe writes on this computer with its size, clears page
previews no conversation shows, script output, temporary files and old logs, and moves uploads to the
Recycle Bin.

### Workflows -- fixed steps instead of a prompt

A scheduled task can hold a **workflow** instead of a prompt: named
inputs plus an ordered list of low-autonomy steps, run by a LangGraph
graph (`src/coscribe/workflows/`). Where a prompt task hands the whole job
to the model each time, a workflow only lets a model decide where a step
says so, and checks what comes out -- for the repeatable, auditable work
(month-end reconciliations, report roll-ups) a free-form agent is too
variable for.

Under **Settings → Allow this step on future runs**, choose a bounded agent
step and a workspace `.txt` report. Review the resolved file and whether the
step may replace it, then save. **Remove permission** returns to prompting.
Approving one call in a run never changes these settings. A task may have
one such permission. The normal read-before-edit rule still applies. Before
allowing a replacement, Coscribe keeps one previous UTF-8 copy in the state
folder at `scheduled_tasks/<task id>.previous.txt`. A later replacement
updates that copy. Deleting the task removes it.

| Step | Model? | What it does |
|---|---|---|
| `tool` | no | Calls one built-in tool with fixed arguments; `{{name}}` references fill in earlier values. |
| `script` | no | Runs a fixed Python script, reviewed once when saved. Earlier values arrive as an `inputs` dict (injected as data, never spliced into the code); the result is the JSON its last output line prints. |
| `llm` | one call, no tools | Returns exactly the declared fields (`text`/`number`/`boolean`/`list`) at temperature 0 where the model supports it. A wrong answer is sent back once with what was wrong, then the step fails. Uses forced structured output where the provider allows it, else asks for bare JSON (DeepSeek's thinking mode refuses forced tool calls). |
| `check` | no | Structured comparisons (`eq`, `ne`, `gt`, `ge`, `lt`, `le`, `contains`, `not_empty`) on references, counts (`{"count": "matches"}`) or literals. Any that fails stops the run (or skips the item, in a loop set to), recording what it compared. |
| `approval` | no | Pauses until a person approves -- only when its `when` condition holds, if it has one. |
| `branch` | no | Runs its `then` steps when a condition holds, else its `otherwise` steps. |
| `loop` | no | Runs its steps once per item of a list, in order, with the item as `{{item}}` (or the name you give it); `collect` keeps one value per pass, saved as a list. A list longer than `max_items` (default 50, at most 200) stops the run instead of being cut short. |

References are checked when the workflow is saved -- a typo, or reading
a value a later step produces, is refused with the step named (`step 3
('Has words') reads 'taly.words', which isn't an input or the result of
an earlier step`). A saved workflow's tool and script steps run without
per-call approval prompts (the task's Permissions apply to prompt tasks):
saving it is the review. Only `approval` steps pause.

Branches and loops scope what they produce. After a branch, a name is
readable only if both arms produce it (that's how a value set either way
is merged); a loop's item and the names made inside it exist per pass, so
only its collected list is readable after it -- and two loops in a row
can both call their item `item`. Steps are numbered in document order,
nested ones included, in messages, the editor and the run view. Blocks
nest at most three deep; a workflow has at most 100 steps in all. Reading
a model step's field it doesn't declare (`summary.text` when it returns
only `summary`) is refused at save time too.

A step that does work (a tool, a script, a model or an agent step) can
say what happens when it fails: try again a few times with a wait
between, then stop the run, skip the step, or run other steps in its
place. A loop can skip an item a step fails on, and the steps under
`after_failure` run when a run fails. A step that can't be undone is
never tried again on its own, and a skipped or replaced step is listed in
the run's report, never counted as done. Decision 0032 has the rules.

Every step's status, timing, output (trimmed) and check results are
recorded on the run as it goes. A run that stops can be taken further:

- `POST /api/scheduled-tasks/{id}/runs/{run_id}/retry` -- re-run from the
  failed step, or from an earlier `step_id` (a check failing because a
  model step returned bad data needs that model step re-run). Steps
  before it aren't re-run: their results come from the run's checkpoint.
- `POST .../runs/{run_id}/answer` with `{"approved": true|false,
  "note": ""}` -- answer a pending approval step. Declining fails the run
  there; retrying that step asks again.

`POST /api/scheduled-tasks/{id}/run` takes optional `{"inputs": {...}}`;
an input left out uses its default. The PDF audit used to verify this is
`tests/fixtures/pdf_error_audit_workflow.json`.

In the web UI, a workflow task's page shows its **inputs** and its
**steps** as a vertical list -- a colored tile per kind, a one-line
summary per step in which values read from inputs (tinted) or earlier
steps (neutral) appear as tokens. Opening a step edits its name and its
kind's own fields: tool arguments, the script, a model step's
instructions, returned fields (type, meaning) and model, a check's
comparisons and literal values, an approval's message and condition.
Each step saves on its own; the server re-validates the whole workflow,
and a refusal shows under that step. **Run now** asks for the inputs
first, prefilled with their defaults.

Building one from scratch: **New task → Build a workflow** creates a task
with no steps (it won't run until it has some) and opens its page. The
**+** between steps (or **Add step** at the end) picks a kind; a tool
step then picks from every built-in and connected tool, searchable, and
gets a form from that tool's own parameters -- types, defaults, required
marks and each argument's meaning from its docstring (`GET /api/tools`
now includes `params`). A check's operands can be a value, a count of
one, or a fixed text/number/yes-no, with the names available at that
point suggested (model steps' fields included). Inputs are edited in
place too. An open step can be moved up or down or deleted; the server
refuses an edit that would leave a step reading something that no longer
comes before it, and says which ("Can't move it there -- step 2 ('Check
the values') reads 'result.q1_total', which isn't an input or the result
of an earlier step"). Renaming a step's result, or an input, rewrites
every later reference to it, so a rename never breaks the steps after.

A workflow run opens as a timeline instead of a conversation: each step's
status, duration and result (a model step's fields as a table, search
hits as rows), updated live as steps finish. A failed step says exactly
what went wrong -- for a check, each comparison with what it found
(`6 ≠ 5`) -- and offers the way on: **Retry this step**, or, when a check
rejected data a model step produced, **Retry from step N** on that model
step; **Edit step N** opens that step on the task page. An approval step
waits as a card with its message, an optional note (kept on the run) and
Approve / Decline. The header names where a run stopped ("Stopped at
step 3"), and the side panel's Progress follows the steps.

In the editor a branch or loop is a card that holds its own lists --
**Then** / **Otherwise**, or **For each** -- each with its own **Add
step** and **+** between steps; a step moves up or down within its list.
Deleting a block says how many steps inside it go too. In a run, a branch
shows the arm it took and the other as "not taken"; a loop shows one
item's pass at a time, with a numbered, colour-coded strip to pick any
item (failed and waiting passes stand out) and the item's own name. A
step failing inside a loop stops the run at that pass: **Retry this
step** (or **Retry from step N**) re-runs from there, on that pass, and
the passes before it are kept, not re-run.

**From a conversation.** Once a conversation has done a task with tools,
**Save as workflow** at the bottom of the side panel (or `/saveworkflow
[name]` in the composer) drafts a workflow from it
(`src/coscribe/workflows/solidify.py`, `POST
/api/threads/{id}/workflow-draft`). A curator model reads the
conversation -- each tool call numbered, with its real arguments and a
trimmed result, failed calls marked -- and keeps only the calls that did
the work: copied arguments, the values that change from run to run
turned into inputs (the original as default), `RunPython` calls
as script steps, judgment as model steps, and checks grounded in what the
conversation verified. Its reply is held to the same save-time rules plus
the real tool catalog (the tool exists, takes those arguments, has its
required ones); a draft that fails goes back with the problems, up to
three tries. The draft opens in the step editor with the curator's
**Worth checking** notes (guesses, values it made inputs, steps it
dropped); edits are validated (`POST /api/workflows/validate`) but not
saved, and **Save as task…** picks when it runs. Nothing is saved until
then.

The chat model can do the same when asked in plain words ("make this a
fixed workflow I can rerun"): its `DraftWorkflow` tool runs the same
curator on the conversation so far, and the result shows in the chat as
a **Fixed workflow draft** card -- step tiles, inputs, the number of
things worth checking -- whose **Review and save** opens the draft page.
Unless the user already said which kind, the model picks one (fixed steps
for work done here with tools, written instructions otherwise) and says
which, so the user can ask for the other.

**Changing a saved task from chat.** Asked to change a task that already
exists, the model changes it in place rather than drafting a copy:

- `ReviseWorkflow(task_id, request)` for a fixed workflow's steps. A
  reviser model gets the saved workflow, the request and the conversation,
  changes only what the request needs (other steps and ids kept), and is
  checked like a new draft; tools it adds that it wasn't shown come back
  with their parameters on the retry. The chat shows a **Workflow
  changes** card listing each change; **Review changes** opens the step
  editor with a "What changes" list, and **Save changes** replaces the
  workflow on the same task.
- `EditScheduledTask(trigger_id, ...)` for the instructions, name,
  schedule, model or approval setting. The review opens the task's edit
  form filled in with the whole task as it would be saved.

Either way the task keeps its runs and notes, and nothing changes until
the user saves.

**Tested before review.** A fixed workflow runs without a model deciding
anything; the assistant works outside the run. After drafting, it runs
the draft once for real with `TestWorkflow` (every step, stopping at the
first failure or before an approval step), fixes what failed with
`ReviseWorkflow(draft_id=...)` and tests again, at most 3 rounds, then
says whether the last test passed. The draft card leads with that
result: passed or failed at which step, the files the steps wrote (rows x
columns for xlsx/csv), and a screenshot of the page the test ended on.
The newest unsaved draft stays pinned at the bottom of the conversation
while its card is out of view.

**When a run fails.** The run stops there -- nothing after the failed
step produces data -- and its page shows the step, the error and a
screenshot of the page at that moment. **Let AI look into it** (with the
default model or one picked beside it) opens a new conversation that
reproduces the failure with `TestWorkflow(task_id=...)`, finds the
cause, and drafts a tested revision for the user to save; it never saves
anything itself. A task's **Look into failures automatically** switch
does this on its own after a failed run (reproducing the task's steps
without asking; anything else still waits for the user). A running run
can be stopped from its page; a stopped run is recorded as stopped, not
failed.

**Notifications** (desktop app): when a task run finishes -- "Completed
· 448 rows · saved to exports/...", "Failed -- <step>: <error>", or
waiting for the user -- set to All, Problems only or Off in Settings >
General. Clicking one opens the run, or the conversation looking into it. In a conversation,
the model sends one with `PushNotification` when a long task finished or needs the person; it
counts as a finished run for "Problems only", and a click opens the conversation.

**Connector tools in steps.** A tool step can call a connected
connector's (MCP) tools, not only built-in ones -- the Office 365
connector's, for example, so a task done once in chat can become fixed
steps. Their parameters come from the tool's
JSON schema (the editor's argument form and the curator's tool list use
them); their text replies become values (JSON decoded, and for replies
laid out as `### Result` / `### Ran Playwright code` sections, the
Result section). The curator is told not to copy element references from
page snapshots (`ref: "e42"`), which change on every load, and to act
through selectors or page scripts that worked instead. A connector that
isn't connected when a run starts stops it before any step runs.

**A task's workspace.** A task can have its own folder (the folder
button in the task form; `workspace` in the API, which must be an
existing folder): its runs read and write there instead of the app's
default workspace. A task saved from a conversation starts with that
conversation's folder.

## Files, documents and artifacts

Each tool's parameters and contract live in its own docstring, which is also what the model reads:
`tests/tool_schemas/` holds one file per tool with its risk tier and whether it is bound or found
through `ToolSearch` (decision 0001). How coscribe should go about a kind of work lives in the built-in
skills (`src/coscribe/builtin_skills/<name>/SKILL.md`). This section only says what exists and
where to read more.

- **Files.** `Glob`, `Grep`, `Read`, `FileInfo` (`READ`) and `Write`,
  `Edit`, `MultiEdit`, `MoveFile`, `CopyFile`, `DeleteFile` (`WRITE_LOCAL`, a delete
  goes to the recycle bin) work inside the conversation's folders (Settings › Workspaces; a
  conversation can be given more, read-only or read-write). `Read` and `Grep` also read and search
  Word, Excel, PowerPoint and PDF files, and `Edit` and `MultiEdit` change the text inside a Word
  file's paragraphs in place, keeping its formatting. Card: `src/coscribe/tools/AGENTS.md`.
- **Checking and handing over.** `CheckDocument` checks a finished Word, Excel, PowerPoint or PDF
  file and reports findings by page, slide, cell or part, and each check it could not run;
  `CompareDocuments` lists what changed between two versions of a Word, Excel or PowerPoint file
  (text and values, not formatting). An edit tool or a script that wrote such a file also gets
  the list of what changed in it, with format, objects and settings. In the chat, a finding, or a changed slide or cell, opens
  the file's preview at its place. `SendUserFile` names a task's finished files, and the reply
  ends with them as its result.
- **Artifacts** (decisions 0015, 0027): what coscribe makes from a source it owns opens in a panel
  beside the conversation and is listed on the Artifacts page, where it can be renamed, copied,
  pinned and deleted.
  - *Doc*: a markdown document edited in the app, with comments for coscribe, exported to
    Markdown, PDF and Word (decision 0025; the Docs skill).
  - *Slides*: a deck written as one SVG page per slide, compiled by `BuildPresentation` into
    native, editable PowerPoint. Supported local edits in the panel, such as some title
    changes, keep the slide's SVG source. Other edits can convert the slide to an HTML
    section (see decisions 0010, 0016-0018, 0020 and 0082, the PPTX Pages skill
    and `PPTX_DESIGN.md`).
  - *Design*: a canvas of HTML artboards with shared variables, panned, zoomed and played in the
    panel, its artboards linked into clickable prototypes (the Design skill).
  - *Dashboard*: a page and its datasets; every figure shows where it came from, and Refresh asks
    coscribe to read the sources again (the Dashboard skill).
  - `ViewPage` lets coscribe see a Design or Dashboard as the app draws it, with a report of
    what a look catches.
- **Cards in chat**: `ShowInteractiveVisual` puts a card the app draws at that point of a reply
  (key figures, a comparison, a check's findings, a chart from given numbers that names their
  source, steps, a checklist, a timeline, a board or a diagram), and `ShowSpreadsheetChart` draws a
  chart from a workbook's ranges without changing the file; its card can ask coscribe to add the
  chart to the workbook, a deck or a Word document.
- **Office files the person brings** are read with `Read` and searched with `Grep`, and changed with the format's own tools: Word through `WriteDocument`,
  `EditDocumentStructure` and the review tools (tracked changes, comments; the Word skill), Excel
  through `WriteCells` and `EditSpreadsheet` with formulas computed by IronCalc (decision 0011;
  the Excel skill), PowerPoint through `WritePresentation` and the template and shape tools for the
  person's own template (the PPTX Slides skill; the PPTX Editing skill for changing slides,
  shapes, pictures, tables and theme colors in place). They are shown, not owned: the Word panel is frozen
  and an Excel file is not an artifact (decisions 0025, 0027).
- **Chinese, Japanese and Korean text.** A Word file coscribe writes is marked in its language
  (`WriteDocument` takes it, or guesses it from the text), and Word and PowerPoint files take one
  East Asian face for body, headings, tables and punctuation, named as Word expects it
  (`tools/office/docx/_style.py`, `apply_cjk_font_fix`).
- **Previews and conversion** use the Microsoft Office or WPS on the machine through COM; a PDF
  and a deck built from SVG pages need no office program, and LibreOffice is an optional engine,
  found or installed on request (decisions 0012, 0026). Without one, a preview or conversion is
  skipped with a reason, never the write.

## Scripts and commands

`RunPython`, `RunNode` and `RunScriptInBackground` run code the model writes, in a
Python venv and an npm directory of their own (Settings › Capabilities installs packages and
chooses the Python; a missing package can also be installed from a card in the chat, decision
0057); `RunCommandInBackground` runs a command line. All are `EXEC` and approved
under the permission mode. `Monitor` passes the lines a background task prints (those matching a
pattern) to the conversation as they come, and `TaskStop` stops one.

- On Windows, where the machine passed the self-test, scripts run in an AppContainer that reaches
  only the conversation's folders (read-write folders without delete), coscribe's own scratch
  folder for its temporary files (with delete, decision 0056) and the interpreter (decision
  0021). Where it failed, scripts are refused unless the person lets that conversation run
  without isolation, which is recorded.
- Command lines run in Codex's Windows sandbox once Settings › Capabilities set it up
  (decision 0022): they write only the conversation's read-write folders, are offline unless the
  workspace lets scripts reach the internet (Sites: Any site), and the person's private folders are hidden by default. Without
  it, a command runs as the user only after the person allowed that, and each one is approved by
  the person, by Auto mode's reviewer, or by nobody in Bypass mode (decision 0062).
- Off Windows, or let out of isolation, code runs as the user; a folder guard then catches
  mistaken writes and is not a security boundary.
- Python and npm package installs (pip, npm) are not scripts: they start from the server's full
  environment, so the person's own mirror, registry and proxy settings apply as they set them.
- A script starts from an allow-list of environment variables, never the server's own (which holds
  the provider keys). Card: `src/coscribe/tools/exec/AGENTS.md`.

## Web search

Use `WebSearch(query, max_results=5)` for current public information and `Grep` for workspace
files. Each result has a title, URL and snippet. Search terms leave the workspace, so keep
private information out of the query. The conversation's network and approval rules still apply.

In **Settings → Providers → Web search**, paid search is on by default. For a supported direct
connection, the account for the model selected in this chat pays for the search.
[DeepSeek](https://api-docs.deepseek.com/guides/search.md) charges US$0.75 per 1,000 successful
searches. Empty results and failures are free.
[Z.AI international](https://docs.z.ai/guides/overview/pricing.md) charges US$0.01 per search.

Turn this setting off to use free engines. Coscribe also asks the free engines when it cannot
verify the selected account, the provider cannot search, or the search fails or returns no
usable results. It never tries another paid account. The switch affects WebSearch only.
`WebFetch` can still use its separate [billable DeepSeek fallback](https://api-docs.deepseek.com/guides/fetch/)
to read an unreachable page when the conversation has no site list.

Optionally, `WebSearch` can ask You.com before the free engines. Set
`COSCRIBE_WEB_SEARCH_BACKEND=youcom` in the environment or `.env`. If
`YDC_API_KEY` is set too, the search uses You.com's Search API with that
key; otherwise it uses You.com's keyless MCP endpoint, with no key. The
selected account's paid search, when it is on, still goes first. If
You.com fails or finds nothing, the search continues with the free engines
as usual, and an error names both. Without the setting, nothing changes
and You.com is never contacted.

## The browser (desktop app)

In the desktop app, Coscribe has its own browser: the **Browser panel**
(the globe button) holds real tabs, and the AI uses those same tabs
through the `browser_*` tools -- `OpenPage`, `ReadPage`,
`Click`, `Type`, `PressKey`,
`SelectOption`, `Hover`, `Scroll`,
`WaitForPage`, `GoBack`, `Tabs`, and for
what a page throws up along the way `AnswerDialog`,
`UploadFile` and `RunPageScript`. The panel
opens by itself when the AI starts, every step happens in front of you (a
blue frame marks the page it's working in, a dot where it clicks, and a
"Coscribe is using the browser · Stop" bar), and you can take over at any
moment -- sign in, solve a CAPTCHA, or point at something: **Select
element** sends one element (a crop plus its text); the **pen** freezes
the page into a screenshot you can mark up -- pen, line, arrow,
rectangle, ellipse or text, in red, blue, green, black or white, with
undo/redo -- and "Add to chat" sends it with the page's title and URL and
any words you wrote on it.

- The AI reads a page as a list of its headings, text, links, buttons and
  fields, each actionable one with a ref (`[ref=e12]`), and acts on refs.
  Clicks and typing are sent as real input events, so sites treat them
  like yours.
- Instead of a ref, an action also takes the element the way the snapshot
  prints it -- `checkbox "All items"`, `textbox "Posting date" #2` for
  the second field of that name -- and waits for it to appear: 30s by
  default, or whatever the step's `timeout` says (up to an hour), so a
  workflow run on a slow network can be given more room in the step
  editor.
  Refs are numbered afresh on every page load, so saved workflows name
  elements this way: drafting a workflow from a conversation rewrites
  each ref into its element's description, and a draft still holding a
  bare ref is sent back to the curator.
- Every step waits for what it set off: a page load, and any request the
  page made since the step began (500ms quiet, at most 8s -- a floor so
  steps don't rush, not a limit: reaching it isn't an error), so pages
  that swap in content by script -- SAP WebGUI, most web apps -- are
  ready for the next step. Anything slower is waited for explicitly:
  `WaitForPage` waits for text to appear or go away ("Generating
  export…"), for an element, or for a download to finish, with a
  `timeout` of up to an hour. Keys include F1–F12 and combinations like
  `Shift+F4`.
- **Downloads** started by the AI's steps are saved without the save
  dialog (which would stall an unattended run) to `downloads/` in the
  conversation's workspace -- a scheduled task's own workspace for its
  runs -- where the AI's file tools can read them and runs don't mix;
  a taken name gets " (1)". The step reports a quick download as
  finished, and a slow one as started, for `WaitForPage(download=True)`
  to wait out; either way the wait takes it, and with `save_to` moves it
  into a folder the conversation can write to, under the site's own file
  name (" (1)" if taken). A workflow drafted from a conversation that
  downloaded something gets a "folder to keep it in" input for this --
  the user's folder if the conversation named one, else `downloads` --
  and in chat the AI asks where to keep downloads before drafting. Your
  own downloads still ask where to save.
- **Popups and tabs**: navigation reuses the current tab. A popup opened
  during AI work stays in the background; tool results report its source
  and available tabs. The AI can select or close it with `Tabs`;
  closing it returns to its source when that page is still open. Download
  waits follow the conversation's files across tab changes and closures.
  Completed downloads close only untouched blank popups, keeping login and
  business pages available. A full tab group refuses extra popups rather
  than replacing the original page. The AI can close several pages in one
  step, or all but the ones it keeps; pages you used or took over, and pages
  another step is still working in, stay open and the result says why. It
  can also read several pages at once. A workflow run's pages stay open
  after it ends unless the workflow ends with a step that closes them.
- **Forms**: one step fills a whole form, dropdowns, checkboxes, radio buttons and date fields
  included, and says which values the page changed. A step can also do several things on a page
  in a row (fill, click, wait), and wait for whichever of several messages appears first.
- **Drag, drop and copy**: the AI drags cards, rows and sliders, drops your files onto a "drop
  files here" area, and copies and pastes between pages with a clipboard of its own, keeping
  formatting in rich text editors. Your own clipboard is never read or changed.
- **Data out**: the AI saves a table or list from a page as a CSV (Excel opens it; the
  spreadsheet tools turn it into a workbook), following a Next button or loading more by
  scrolling to gather every page, and saves a page as a PDF. In a workflow, the next step reads
  the file it wrote; a file already there is kept and the new one gets a new name.
- **Sign-in handover**: when a step fails because the site now shows a sign-in form, asks for a
  verification code or a captcha, a workflow run waits and notifies you instead of failing or
  trying to click past it; you do it on that page in the browser panel and press Done, and the
  step runs again. In a conversation the AI asks you the same way.
- **Pictures and watching**: for what a page doesn't name (a canvas, a chart, an icon without a
  label) the AI looks at the page as a picture and clicks by position. It can read the text next
  to a label ("Price"), so a scheduled task can watch a page: it ends quietly while the value is
  the same and notifies you with the new one ("Completed · Price: ¥89") when it changes.
- **Stop** also reaches the desktop app: the step in progress there (a
  wait can run for an hour) ends at once, and steps that conversation
  had queued are dropped.
- **Iframes**, including ones from other sites (payment widgets, embedded
  forms), show indented under their `iframe` line with refs like
  `[ref=f1e3]` that click and type the same way. To keep embedded pages
  from crowding out the page itself: frames smaller than 80×40 or hidden
  are left out, each frame shows at most 80 lines / 5000 characters (the
  note says which address to open for the rest), and frames nest at most
  two deep.
- **Dialogs**: when a page opens an alert or confirm, the step's result
  says so and the AI answers it with `AnswerDialog` (OK or
  Cancel); nothing else runs on that page until it's answered, by the AI
  or by you in the dialog box itself. `prompt()` never appears: Electron
  doesn't support it and answers it as cancelled.
- **Uploads**: `UploadFile` puts files from the conversation's
  folders into a file field, or into the upload button most sites put in
  front of a hidden one -- the system file dialog is caught and answered
  instead of popping up. Paths outside the folders the conversation can
  read are refused.
- **`RunPageScript`** runs a JavaScript expression in the page, for
  what a snapshot doesn't show; it needs approval like running a script.
- Sign-ins persist in the browser's own profile, separate from your
  everyday browser (⋮ → "Clear browsing data…" clears it; ⋮ → "Save
  screenshot…" saves the page as a PNG). Sites get no
  camera, microphone, location or notification permission.
- **Site permission**: each site in the conversation's workspace has a
  browser level (decision 0050): Use without asking goes ahead, Not in the
  browser is refused, and for any other site, the first time the AI's
  browser tools touch it in a conversation, the Browser panel asks -- Don't
  allow, Allow for this chat, or Always allow. Always allow sets the site to
  Use without asking in that conversation's workspace; ⋮ → "Manage allowed
  sites…" opens the workspace, where Sites holds every level. A site set to
  Use without asking is how an unattended scheduled task gets through
  without a prompt (an unanswered prompt counts as no after three minutes).
  The level holds for every site a step's page goes on to, through a redirect,
  a link or a new tab (decision 0104).
  The app's older global list is moved once into the workspaces that reach
  each site, then emptied.
- Up to 9 tabs, as in Claude's browser: past that "+" is disabled, a link
  that would open a new tab loads in the current one, and the AI is told
  to close or reuse a tab.
- **Links** in chat messages open in a Browser panel tab (⋮ → "Open links
  in built-in browser" switches to your own browser); the app window
  never navigates away.
- Beyond the site prompt, reading a page needs no approval; clicking,
  typing, pressing keys, choosing options, answering dialogs and
  uploading are gated like other actions with outside effects (automatic in Auto mode unless the reviewer
  objects). The AI is told
  never to type passwords or payment details and to ask before anything
  that sends, buys, posts or deletes.
- Only http/https pages: the AI can't open `file://` pages to get around
  the folders a conversation has.
- No cookie import from your everyday browser: Chrome and Edge encrypt
  their cookies with an app-bound key other programs can't use, so only
  Firefox could be read, and bringing live sign-ins into a browser an AI
  drives isn't worth that narrow gain. Sign in once in the Browser panel
  instead; it stays signed in.
- This replaces the Playwright connector, which is no longer in the
  connector catalog: it drove a separate browser window with none of the
  panel's sign-ins, and returned a full page snapshot after every action.
  If you still have one configured, the AI is told not to use it for
  pages in Coscribe's browser.
- How it's wired: the desktop app starts the server with a random token,
  connects to `/internal/browser-host` with it and carries out each
  command on its tabs (`office-agent-desktop/src/main/browserAgent.ts`);
  no remote-debugging port is opened. Pages, frames, dialogs and input go
  through the DevTools protocol in-process (`webContents.debugger`,
  `browserCdp.ts`), attached to a tab on the AI's first step there -- a
  tab you only browse stays a plain one. The new tools are loaded on
  demand like other less-used tools, so a conversation that never meets a
  dialog or an upload doesn't carry them. Outside the desktop app the tools
  aren't offered, and the Browser panel falls back to a screencast of a
  headless browser.

## Skills

Every skill is a folder with a `SKILL.md` (a YAML `description` and optional
`name`, then Markdown instructions). A missing name defaults to the folder name.
Reference files and scripts can sit beside `SKILL.md`, as in [Claude Code
skills](https://code.claude.com/docs/en/skills). A plugin can contain skills,
connectors or both (decision 0058). **Settings → Plugins**
lists installed plugins and includes filters for **All**, **Connectors** and **Skills**.
**Find and add more plugins** opens the wide marketplace. **Show all** opens
the full list for **Your plugins** or **Popular plugins**. The back arrow
returns to the list with its search, filters and scroll position intact.
Skills can come from these sources.

- **Built into Coscribe**: *PPTX Pages*, *PPTX Slides*, *PPTX Editing*, *Excel
  Spreadsheets*, *Word Documents*, *Docs*, *Design*, *Dashboard*, *markdown*, *Skill
  Creator* and *pdf-forms* (`src/coscribe/builtin_skills/`). They can be switched off but not
  removed. Use `/pdf-forms` to fill in fields or place answers on a blank form. Other PDF
  work stays with Coscribe's own tools. *PPTX Pages* is a plugin in the Claude form that also brings one of Coscribe's own
  tools, `BuildPresentation` (its manifest's `coscribe.tools`); only a plugin built into
  Coscribe can bring a tool. Switched off, its skill is not offered and its tool is neither
  found by the model nor run: the model is told the plugin is off and does the work another
  way. The tools bound to the model keep their shape (decision 0001).
- **From Anthropic** (in the marketplace): skills from
  [anthropics/skills](https://github.com/anthropics/skills) that work with
  Coscribe's own tools (algorithmic-art, brand-guidelines, canvas-design and more) and from
  [anthropics/knowledge-work-plugins](https://github.com/anthropics/knowledge-work-plugins)
  (legal, finance, marketing and other office work). Nothing is bundled: **Add** downloads that one skill's
  files, pinned to one upstream commit, and checks each against a SHA-256
  in `src/coscribe/skill_catalog.json` before it lands (see
  `scripts/build_skill_catalog.py` to regenerate the catalog). Anthropic's
  [document skills](https://github.com/anthropics/skills/tree/719bc4d770751e89b8937629f83a2f87bcdef070/skills)
  are Apache-2.0. **PDF** adds the original `/pdf` skill. You can switch it
  off, remove it, or install it again independently of the built-in `/pdf-forms`.
- **From your sources**: The marketplace's **Add a source** takes a GitHub repository with a
  `marketplace.json` in the Claude form (in `.claude-plugin/`) or the Codex form (in
  `.agents/plugins/`), such as a company's own or `openai/plugins`. Coscribe
  pins the marketplace and lists its entries. Opening a `url` or `git-subdir` entry reads
  the public GitHub repository and folder it names at the specified `sha`. Without a SHA,
  Coscribe pins the specified `ref` or the default branch on first open. Check the repository,
  commit, license and files before choosing **Add**. Coscribe verifies each file against its
  Git blob hash. For a symbolic link it copies the target from the same commit and
  checks the target's own hash. Missing targets, cycles and links outside the plugin
  folder prevent installation. Connectors need separate setup. An
  unreadable plugin stays listed with a reason. Command sources never run.
  Sources live in `<COSCRIBE_STATE_DIR>/plugin_sources.json`. Add a source again to refresh
  its saved list, including lists saved before external repositories were supported.
  **Add → Manage sources** lets you remove a source while keeping its installed plugins.
- **Local folders** in `COSCRIBE_SKILLS_DIR` (default
  `./skills`), whether dropped in by hand, uploaded (Add → Upload a plugin or skill,
  `.zip`/`.skill`/`.plugin`/`.md`) or written with Add → Create with Coscribe. A folder there may also be a whole Claude or Codex plugin (a
  `plugin.json` in `.claude-plugin/`, `.codex-plugin/` or its root, and a
  `skills/` folder). Its components appear together in one row.

The **Created by you** filter includes locally authored standalone skills and
manually added connectors. To include an uploaded plugin or skill, choose
**Mark as mine**. Removing the upload clears that mark.

Open a plugin to see its source, version, license when declared, skills and connectors.
A configured connector opens its existing page when its name and endpoint or local
command and arguments match. Installing starts no services, adds no connectors and
grants no permissions. A package containing only commands, agents or hooks cannot be added.

When two skills share a name, invoke them separately with commands such as
`/sales:onboarding` and `/support:onboarding`. A unique skill still accepts its short
command. Switches and files belong to the selected skill. **Overview** shows its
description and the tools it mentions. **Files** shows its file tree (Markdown
renders with a preview/source toggle, other text files show with line
numbers); a plugin's skill goes back to its plugin and is removed only with
it. The **…** menu turns a skill off, exports it or removes it. **Export as .zip** gives the
plugin's or skill's folder as it is (links and Coscribe's own source note left out), which
Add → Upload takes back. PPTX Pages exports its skill only: its build tool is part of Coscribe.

**On/off is global**: a switched-off skill isn't offered in any
conversation, and the change applies from the next message, including in
conversations already open. Every skill is on until switched off; the
off-set lives in `<COSCRIBE_STATE_DIR>/skills.json`. Being on only means a
skill is *offered*: the Coordinator still decides for itself whether a
turn calls `Skill(name)`. A skill never narrows the *tool* set.

Every enabled skill's name and description are always visible to the
Coordinator (so it knows what's on offer and when to reach for one); the
full body is loaded on demand via `Skill(name)`, and
`ReadSkillFile(name, path)` reads any bundled reference/asset file the
instructions point to. Both are low risk, no approval needed — same tier as
`Read`. Whether to actually call `Skill` (and, later,
`ReviewWork`) is left to the model's judgment, the same "instructed, not
enforced" philosophy the [Subagent delegation and
review](#subagent-delegation-and-review) section below explains for
`ReviewWork` itself — a skill toggle widens what's on offer, it doesn't
force a review step.

## Memory

The file at `COSCRIBE_MEMORY_PATH` (default `./MEMORY.md`, auto-created,
gitignored by default -- track it yourself if you want shared/team memory) holds
your global instructions: Settings › General › Global instructions edits it (up to 2,000
characters: longer text is kept but not saved from there until it is shortened), and whatever
is in it is sent to the model in every conversation. Only you write to it: the
model can offer a line with `Remember` (when you say "always..." or "from now on..."), shown
as a question card, and the line is added only if you press Save everywhere. The same card offers
Save for this folder, which adds it to the folder's own notes, `.coscribe/memory.md`, read only
when a conversation works in that folder. A folder's notes and its skills in
`.coscribe/skills/<name>/SKILL.md` are used once you press "Use them" under "About this folder"
in the side panel, and asked about again when they change outside coscribe (decision 0044). It is meant to stay a short, curated list (a
preference, a stable detail) -- not a running log, and not addressed by
`/compact` (which only
ever touches a single thread's conversation history, a much faster-growing
and more urgent problem than a short memory file).

## Subagent delegation and review

The Coordinator can hand a self-contained task to a sub-agent
(`runtime_lg/subagents.py`'s `build_delegation_tools`):

- `Agent(description, prompt, instructions="", model="", tool_names="", kind="", required_write_tool="", run_in_background=False)`
  waits for the sub-agent's report; with `run_in_background=True` it returns a
  `task_id` at once. Only the report re-enters the conversation. A message you
  send while the Coordinator waits moves the task to the background, so the reply
  comes now and the report arrives later as a background one does (`DelegateToCode`
  does the same); Stop still stops it.
- **Kinds** (`runtime_lg/subagent_kinds.py`): `kind="research"` finds things
  in files and on the web and reports each with its source, with read-only
  tools; `kind="check"` confirms the figures and statements it is given
  against their sources, with read-only tools and scripts. The call's own
  `instructions` and `tool_names` take the kind's place.
- **A background sub-agent reports back by itself**: when it succeeds,
  fails, or you stop it from the panel, its report (or error) arrives in
  the conversation as a message of its own -- drawn as a "Sub-agent
  finished / failed / stopped" card -- and starts a
  turn right away, or right after the turn in progress. No polling, and no
  wake to set up. With nobody typing, a chain of these turns (a report,
  another sub-agent, its report...) is asked to wind down on the third and
  stops starting turns after the fifth, until the user speaks.
  `CheckAgent` shows one still running; `TaskStop` stops one, or a background script or command.
- **A step budget**: a sub-agent runs under Settings → General → Max
  turns and is told so, with an instruction to keep the work in
  proportion to the task. One that uses every step is asked for its
  report from what it actually did, rather than ending on the cap's bare
  "Model call limits exceeded".
- **A hung model call fails the run**: 180 seconds without a single
  streamed token from the model ends a sub-agent with that error (tool
  calls aren't timed -- a slow tool isn't a hung one).
- **Model**: any configured model (`provider:model`); empty means the
  conversation's own. When more than one is configured, the Coordinator asks
  the user which to use the first time it delegates.
- **Tools and folders**: by default the sub-agent gets the Coordinator's own
  tools (found through `ToolSearch` when tool deferral is on), bound to the
  conversation's folders; a kind or `tool_names` narrows that. A task that must create or
  change a file names its write tool in `required_write_tool`; a call whose tools lack it is
  refused before the sub-agent starts. Tools bound
  to the parent's own conversation stay with the parent: the sub-agent
  list/check/stop tools (a sub-agent listing them finds itself "running"
  and takes its task as someone else's), wakes, and the to-do list.
- **Approvals** go through the conversation's own policy -- plan mode,
  Accept Edits, exec policy and hooks apply as they do to the Coordinator;
  Auto mode's reviewer also sees the task the sub-agent was handed, so "use
  a sub-agent, don't do it yourself" doesn't read as a ban on the
  sub-agent doing it --
  and a call that needs the user is answered in the **Sub Agents** panel,
  which opens by itself to it. A background sub-agent can ask after the
  parent's turn has ended, or with no tab open; it waits until answered.
- **Sub Agents panel** (the header's branch icon; it and the Browser panel
  share the right side, one at a time): running sub-agents as
  cards with elapsed time, model, tokens, tool uses, what each is doing and
  a Stop button; finished ones folded under "Finished N" with a clear
  button. Opening one shows its model, the prompt it was given, and its
  transcript drawn like the chat. Stop on the parent's turn also stops the
  sub-agents it's waiting for; background ones keep going.
- A sub-agent's transcript lives in memory, so a server restart loses it
  (its record and report stay).
- `ReviewWork(original_request, summary_of_work, file_path="", preview_name="")`
  -- runs a fixed Reviewer persona (a fresh agent that didn't do the work)
  to check a result against what was actually asked, before the Coordinator
  finalizes or acts on it. Unlike `Agent`, the Reviewer isn't given a
  free tool whitelist -- it always gets the same fixed, read-only toolset
  (`Read`, `Grep`, `Glob` and `FileInfo`, plus every tool with
  `category="documents"` and no approval requirement), so passing
  `file_path` lets it independently read the actual file rather than just
  trusting the Coordinator's own summary. Pass a write tool's `preview_path`
  as `preview_name` to request a layout check. The Reviewer sees the
  rendered image only if its model supports vision and the preview is
  available. Otherwise the image is omitted and the result says
  "Layout not checked." Treat the layout as unverified even if the text
  review passes. In a live test on a slide with a full-bleed background,
  the Reviewer independently identified the legibility problem, suggested
  the right fix (a semi-transparent overlay), and caught a stray bullet
  point and an alignment inconsistency nobody had pointed out to it.
  **Cross-provider verification** (a follow-up pass to the initial
  Gemini-only test above): `ReviewWork`'s image content block is the
  standard LangChain OpenAI-style shape (`{"type": "image_url",
  "image_url": {"url": "data:image/png;base64,..."}}`). Reading the
  installed `langchain-anthropic`/`langchain-google-genai`/
  `langchain-openai` source confirms all three convert it correctly into
  each provider's native multimodal format (`langchain_anthropic`'s
  `_format_image()` regex-matches this exact data-URI shape and converts
  it to Anthropic's native `base64` block). Live-verified for two of the
  three wired code paths: Gemini (above), and the `ChatOpenAI` class
  shared by both the native `openai:` provider and any custom
  OpenAI-compatible provider (tested against a real vision model on a
  configured custom provider -- the model correctly engaged with the
  image's content, not just echoed text). The native Anthropic path has
  no live Anthropic API key available in this environment, but got an
  indirect check: routing `ChatAnthropic` at DeepSeek's
  Claude-SDK-compatible endpoint (same `ChatAnthropic` class, same
  `_format_image` conversion code, different `base_url`) confirmed the
  image block reaches the model layer intact -- it correctly answered
  "yes" to "is an image attached" only when one actually was sent -- but
  the described content was fabricated, consistent with the model behind
  that endpoint not having real vision capability rather than a
  conversion bug. Net: the format-conversion code itself is verified
  correct; whether a genuinely vision-capable Claude model gives
  `ReviewWork` useful judgment on a real screenshot is still unconfirmed,
  for lack of a real Anthropic API key to test against.
  The reviewer answers with a summary and findings in `CheckDocument`'s shape
  (`runtime_lg/review_report.py`), so the chat lists them and a finding's place opens the file
  there; a reply in another shape comes back as its text.

`ARCHITECTURE.md` describes "Specialist agents" as domain-divided experts
with tool sets decided by configured MCP/Skills -- in practice that's not a
fixed roster of named agent types, it's `Agent` used ad hoc with
whatever instructions and tool subset fit the sub-task at hand. The Reviewer
is the one genuinely new, dedicated agent role.

A sub-agent can never be given `Agent`, `ReviewWork`,
`AskUserQuestion`, `CreateScheduledTask` or `DraftWorkflow`, so
delegation can't recurse and questions stay with the user's own
conversation.

## The code module (optional)

A coding agent, [Codex](https://github.com/openai/codex) (Apache-2.0), as
Coscribe's second agent. It writes and runs code in your folder: scripts
that process your files, tools you'll reuse, fixes for a script that fails.
It's an assistant to the chat, not a mode of its own: you talk to the chat,
and the chat hands over what needs real code.

- **From a chat**: with *Chats can hand tasks to Code* on (Settings › Capabilities,
  or `COSCRIBE_CODE_MODULE_ENABLED=true`), a chat can hand a programming
  task to it through `DelegateToCode`; the run shows in the Sub Agents panel,
  where you watch, approve and stop it.
- **Follow-ups**: when you ask for changes to what a code task made, the
  chat carries on from that task (`continue_task`): Codex resumes the same
  thread, so it remembers what it did and sees its own files, and the chat
  only says what to change. The follow-up is a task of its own in the Sub
  Agents panel, listed next to the one it continues. If Codex no longer has
  the thread, it is given the earlier task and its report instead.
- **Models**: Codex only speaks OpenAI's Responses API -- OpenAI, or a
  custom provider that serves `/responses` (DeepSeek does). It runs on *Model
  for code* (`COSCRIBE_CODE_MODEL`), or the chat's own model when that's
  unset; when the chat uses a model Codex can't (Claude, Gemini), the chat
  is told to ask you to pick one in Settings › Capabilities.
- **Download**: nothing is bundled with the app. The pinned Codex build
  (~111 MB download, ~330 MB on disk on Windows) is fetched into the state
  directory the first time it's used, or from Settings › Capabilities, which can
  also remove it; the download is checked against pinned hashes.
- **Approvals**: a file change comes to you as an approval under the permission mode; *Approve*
  answers one card, *Allow for this task* that kind of change for the rest of the task, and
  *Change files without asking* in Settings › Capabilities allows it for good (Plan mode still
  declines). Commands run only where the command sandbox is set up (Settings › Capabilities,
  decision 0022), under a profile that holds them to the folder; elsewhere a command is refused
  without a card, except a plain read of the folder (`ls`, `cat`, `grep`, ... or on Windows
  `Get-ChildItem`, `Get-Content`, `Select-String`, ... with nothing that writes, chains or leaves
  the folder; Coscribe decides this itself, not Codex). Stop ends the commands it started.

Not there yet: a run on real Windows.

## MCP servers

Set `COSCRIBE_MCP_CONFIG_PATH` in `.env` to a JSON file in the same
`mcpServers` shape as Claude Desktop's config to give the Coordinator tools
from external MCP servers (document processing, browser automation, etc. —
see `../ARCHITECTURE.md`):

```json
{
  "mcpServers": {
    "custom-db": {
      "command": "npx",
      "args": ["my-mcp-server"],
      "env": { "API_KEY": "..." }
    }
  }
}
```

Same schema Claude Desktop, Claude Code, and Cursor all use for local
(stdio) MCP servers -- `command`/`args`/`env` per server, keyed by name --
since it's the shape Anthropic's own MCP spec examples popularized, not
something Coscribe invented. A remote server is an entry with a
`server_url` (and optional `headers`) instead.

When a request needs a service no connector reaches yet, the assistant can offer one from the
catalog on a card in the chat. **Connect** (or **Sign in again**) opens that connector's page
below; once it is connected, the conversation carries on by itself. **Not now** keeps it from
offering that connector again in the conversation. A connector still connecting when a
conversation starts can be waited for with `WaitForMcpServers`; its tools come in the next turn,
since a turn's tool list is fixed.

**Settings → Plugins → Connectors** filters your installed plugins.
Saved services that are offline or waiting for sign-in appear under **Needs attention**.
**Find and add more plugins** opens the marketplace. **Add → Add custom
connector** takes a name and an MCP server URL, or -- "Run a local command
instead" -- a command, arguments and environment variables (one
`KEY=value` per line). `env` and header values are never echoed back to
the browser after saving, only masked.

Click a connector for its page. A catalog one not added yet shows what it
is, who makes it and its package, with **Connect**. For an added connector,
choose **Remove connector** on its page or in the row menu. Confirming
**Remove** clears its saved configuration, tool permissions and local
sign-in data. Installed plugins stay in place. **Cancel** keeps the connection.

The page’s **…** menu offers **Reconnect** and, when the arguments pin a
`package@version`, **Check for updates**. Coscribe looks up the version
on npm and updates that one argument in place.

**Tool permissions** groups the connector's tools into "Read-only tools" and
"Write/delete tools" (the server's own `readOnlyHint`; a tool without one
counts as write/delete), each set to **Always allow** (runs without asking,
not even Auto mode's reviewer), **Needs approval** (the default: the
conversation's mode decides, as for `Write`) or **Blocked** (the
model never sees it). Expand a tool to read its full description, exact
name and registered input schema. Search by name, title or summary.
A group menu applies to the matching tools in that group and shows how
many it will change. Permissions are kept in
`connector_permissions.json` in the state folder. Changes apply to open
conversations at once.

Tool names are always prefixed with the server name to avoid colliding with
the built-in file tools. A server that fails to connect at startup (or the
config file itself being missing) is skipped with a warning rather than
blocking the others or crashing the process. Adding, removing, updating or
changing permissions takes effect right away, open conversations included;
the `coscribe` CLI reads MCP config once per invocation and doesn't apply
the permissions.

A file a connector hands back as an HTTPS link (an export, a download) never reaches the model
as that link: the result carries a reference valid for 15 minutes instead, and
`SaveConnectorFile` streams the original bytes into the workspace's `downloads/` folder
(at most 100 MB, `conversation/connector_files.py`). Each redirect is checked against the
workspace's network rules, an existing file is never overwritten (the new one takes another name), and a failed transfer
leaves no partial file. The saved file shows in Outputs and above the message box.

Catalog entries pin an exact package version rather than `@latest` --
an unpinned tag makes `npx` hit the npm registry on every startup just
to check for a newer version.

The built-in catalog no longer includes `git`/`github` entries (and the
GitHub OAuth Device Flow sign-in button that used to come with the
`github` one) -- Coscribe is a general file/task automation assistant,
not a developer coding tool, so a git/GitHub connector isn't relevant to
its target audience by default. Either is still addable by hand as a
custom connector for anyone who specifically wants one.

The web UI's **+** → **Add connectors** panel edits this same file for
you (see the Web UI section) instead of you writing this JSON by hand —
functionally identical either way.

## Custom LLM providers

Beyond the built-in `anthropic:`/`openai:`/`gemini:` prefixes, any
OpenAI-compatible API can be registered as its own model prefix by setting
`COSCRIBE_PROVIDERS_CONFIG_PATH` in `.env` to a JSON file:

```json
{
  "providers": {
    "deepseek": { "base_url": "https://api.deepseek.com/v1", "api_key": "sk-..." }
  }
}
```

Once registered, use it like any other model, e.g.
`COSCRIBE_DEFAULT_MODEL=deepseek:<a real current model id from DeepSeek's
own docs>` -- deliberately not a specific example model id here: a
vendor's own model lineup is outside this project's control and turns
over on its own schedule, so a hardcoded example goes stale (a real,
live-hit case: this doc used to say `deepseek-v4-flash`, which was
already wrong by the time a user tried it -- see
`runtime_lg/README.md`'s matching note). No provider-specific code is
needed for the existing OpenAI-compatible configuration. To choose a different
adapter, set `api_format` to `responses` or `azure`. For versioned Azure, set
`base_url` to the resource endpoint, set `api_version` to the version used
by your deployment, and use the deployment name as the model ID.
`extra_headers` (a list of `{"name", "value"}`, Settings › Providers › Advanced) adds request
headers; `{session_id}` in a value becomes an id fixed for the conversation, and a base URL under
`https://opencode.ai/inference/go` gets OpenCode Go's `x-opencode-session` by itself. The values
are plain text in the file, so a key doesn't belong there.
`models` in the file are the models turned on for that provider and
`default_model` the one a new conversation starts with; the composer's model
pill offers exactly the models turned on, so the Providers page requires at
least one (the catalog leaves the default blank for third-party vendors, for
the same staleness reason). A built-in provider keeps the same two in `.env`
(`COSCRIBE_<PROVIDER>_MODELS`, comma-separated, and
`COSCRIBE_<PROVIDER>_DEFAULT_MODEL`).

The web UI's **Settings → Providers** tab edits this same file for you. It is
laid out like Connectors: **Yours** lists what is added (logo, default model,
the key's last four characters), **Discover** shows the catalog
(`web/provider_catalog.py`) as cards with each provider's logo, and each
provider has its own page with a link to where its key is made. The catalog
holds the three built-in providers (Anthropic, OpenAI, Gemini, configured by
API key rather than base URL) and OpenAI-compatible presets: DeepSeek, Kimi,
GLM, Qwen, Doubao, MiniMax, SiliconFlow, OpenRouter, Mistral, xAI, Groq,
Together AI, Fireworks AI, Cerebras, and local Ollama and LM Studio. They are
conveniences, not a limit: **Add → Add custom provider** takes any other
OpenAI-compatible API, including Responses and versioned Azure deployments.
None pre-fills a guessed default model (see above).
Adding or removing a provider is saved immediately, no restart needed, and
takes effect in already-open conversations too. A provider's page has a
**Models** section listing the models the provider offers this key
(`POST /api/providers/models`): an OpenAI-compatible provider's `/models`,
Anthropic's own `GET /v1/models`, Gemini's through its OpenAI compatibility
layer. Switch on the ones the model pill should offer; **Make default** picks a
new conversation's model. Hovering a model shows what the bundled catalog says
it can do: its native input and output (vision, PDF, audio, video), effort
levels, context window, no tool calls; or that the catalog doesn't list it
(decision 0055). You can enter a model ID at any time. For versioned Azure,
enter the deployment name manually. For a custom provider, **Test** streams a
tool call and then the model's reply using the tool's result (`POST
/api/providers/test`), and says which step failed. It uses the current form
without saving it and applies the same default effort as a new conversation where
the model supports it. The pill shows four models (the
current one and the most recently picked, in this browser) and the rest under
**More models**, with the same hover tip.

## Secrets storage

Coscribe writes credential files with owner-only permissions (`0o600`).
The `keyring` package gives Coscribe access to macOS Keychain, Windows
Credential Locker or a Linux Secret Service or KWallet daemon.

When you add or change a built-in provider API key or proxy password in
Settings, Coscribe verifies the new value in the operating system's keychain
before saving a reference in `.env`. If the keychain is unavailable, Settings
refuses the change. Coscribe still reads existing plaintext values and leaves
them in place when you change other settings.

Custom provider keys in `providers.json` and the `env` and header values for
[MCP servers](#mcp-servers) in `mcp.json`, including a connected GitHub token,
use the keychain when available. They can still fall back to plaintext in
the owner-only file.

A keychain-backed secret doesn't travel with a
copied `.env`/`state_dir` the way a plaintext one does -- if you move
Coscribe's config to a different machine (or the keychain becomes
unavailable for any other reason) and it can't read a secret back, it
tells you plainly rather than silently breaking; just re-enter that key/
token via Settings.

Saved logins for the built-in browser are secrets with a user name
([decision 0064](../docs/decisions/0064-a-saved-login-is-typed-into-its-own-site.md)): Settings ›
Browser adds, changes and deletes them, and clears the browser's cookies and site data; Settings ›
Secrets lists only the secrets for web requests. After you sign in to a site by hand in the
Browser panel, the panel offers to save that login; a saved one joins the conversation's workspace.

## Hooks

Set `COSCRIBE_HOOKS_CONFIG_PATH` in `.env` to a JSON file listing shell
commands per lifecycle event:

```json
{
  "PreToolUse": ["./hooks/audit.sh"],
  "PostToolUse": ["./hooks/log.sh"],
  "SessionStart": ["./hooks/notify.sh"]
}
```

Each command receives a JSON payload on stdin describing the event
(`event`, `tool_name`, `arguments`, `agent_name`, plus `result` for
PostToolUse or `thread_id` for SessionStart) and is interpreted by its exit
code:

- **PreToolUse** runs before *every* tool call, regardless of risk level or
  Plan Mode/Accept Edits Mode — it's a governance/audit layer independent of
  the built-in risk classification. A nonzero exit denies the call outright
  (no approval prompt reached); stderr becomes the reason shown to the model,
  the same way a user-denied or Plan-Mode-denied call already surfaces.
- **PostToolUse** runs after a tool call succeeds, for logging or side
  effects. It can't undo the action; a failing hook is only logged as a
  warning.
- **SessionStart** runs once when the CLI starts. A failing hook is logged
  as a warning rather than blocking startup, same tolerance as a broken MCP
  server or malformed skill.

Hooks run arbitrary shell commands with your own permissions — only point
this at configuration you trust, same trust model as an MCP server's
`command`/`args`.

## Web UI

The frontend is a React + TypeScript app in `frontend/` (a sibling
Node/TS project, not part of this Python package) -- see
`frontend/README.md` for its dev loop, architecture, and live-verified
feature-parity notes. `npm run build` there compiles straight into
`src/coscribe/web/static/`, which is what `coscribe-web` below
actually serves; that directory is a build artifact (gitignored), not
hand-edited source.

If [Setup](#setup) above already included the `web` extra and the
`npm run build` step, just run:

```bash
coscribe-web          # binds 127.0.0.1:8000 by default
```

If `coscribe-web` isn't on `PATH` (e.g. right after installing, or in some
Windows shells), `python -m coscribe.web.app` runs the identical entry
point without depending on `PATH` at all.

A local, single-user web UI covering the same ground as the CLI: a chat
pane, an approval prompt for anything requiring approval, and a live task
panel -- the three pieces `../ARCHITECTURE.md` calls out as the core UI.
Hooks configuration stays file-based, same as the CLI; MCP and Skills now
have a friendlier path too (see below), but hand-editing their config
files still works exactly as before.

`coscribe-web [--host HOST] [--port PORT]` starts a FastAPI process
that serves the frontend and a `/ws/<thread-id>` WebSocket per
conversation; opening `/` generates a thread id and puts it in the URL
(`?thread=...`), so reloading or revisiting that URL resumes the same
thread, same as `coscribe --thread <id>`. The mode pill below the message box changes the
conversation mode through the same slash commands as the CLI. Until Bypass is allowed, its menu
ends with a link to the Bypass switch in Settings › General; once you turn on that switch, Bypass is
a fifth choice in the menu.

The server answers only requests whose `Host` is `localhost`, `127.0.0.1` or `::1` and, when a
browser sends an `Origin`, only that same set (a page on another site, or a rebound hostname,
is refused with 403 and a WebSocket is closed). To serve it under another name, for example with
`--host 0.0.0.0` or behind a reverse proxy, list the names in `COSCRIBE_ALLOWED_HOSTS`
(comma-separated, host names without ports): `COSCRIBE_ALLOWED_HOSTS=coscribe.lan coscribe-web --host 0.0.0.0`.
`--host <name>` for a specific name adds that name by itself.
The web layer (`src/coscribe/web/app.py` + `conversation/session.py`) runs
directly on runtime_lg -- `ChatSessionLG` compiles and drives a LangGraph
agent per thread, it isn't a bridge in front of a separate execution
engine.

**Panel layout** in Settings → General → Appearance offers two ways to work.
**Flexible** is the default. Drag panel headers or dividers to arrange multiple tools
around the conversation. **Tabbed** shares one panel between tools. Use **Show side panel**
and select a tool, or open a file to see it in Viewer. Select a tab
to return to it. The browser's own pages stay inside Browser. Drag the divider to
resize the panel. Hover over **Expand** or focus it and press Down to move the
tab group to any edge of the conversation. Click **Expand** to fill the workspace
and **Restore** to return. On desktop, **Move to new window** detaches the
active tool if it supports a separate window.

In Tabbed, **Show side panel** opens the tool list when you have no tabs.
Use **+** to add another tool. The side panel button shows unread replies
and background task counts even when the panel is closed. In Flexible,
use **More → Edit toolbar** to choose pinned tools. In the web app, either menu
includes **Keyboard shortcuts**. Press `?` outside the message box to open
the list directly.

Hide the whole panel to give the conversation more room. Its button brings back
the same tabs, selection and width. Each conversation remembers these choices
until the main window reloads. The × on a tab closes just that tool. Switching
back to Flexible restores the arrangement of the panels that are still open.

Right-click a tool tab, a file tab or a desktop browser tab, or focus it and
press Shift+F10. **Reorder** moves that tab left or right without changing
which tab you're viewing. You can close that tab, the others, the tabs to
its right or all tabs in the same row. Closing a file tab keeps the file
on disk. Closing all browser tabs leaves a blank page. For a web page, the
menu also offers to open it in your system's default browser.

A blue dot on **Side chat** marks a new reply. An amber number on
**Background tasks** counts requests waiting for approval. Click the number
to review the oldest request, or the tab name to resume where you left off.
**Task details** shows the current step and folds empty sections. Sections
you open or close by hand keep that choice while the tool stays mounted.

In the web app, **Browser** fits pages to the Tabbed panel after you finish
resizing it. Expand the panel for a wider view. Flexible keeps the desktop
viewport. When the toolbar is narrow, open **More page actions** for Forward,
Reload and Select element.

As the conversation narrows, the workspace and permission buttons show icons.
The effort control turns into a small level indicator. Hover over a control to
read its label. The attachment and send buttons move below the draft so the
text can use the full width of the message box.

**Files** opens a temporary preview when you select a file. Double-click a file
or pin its tab to keep it open. Choose **Compare** to see two files together.
If only one file is open, pick a second in the file tree. With several tabs
open, Compare starts with the current tab and its neighbour. Select a preview
before switching its file or showing its source. Each preview scrolls separately.
The two files sit side by side when there is room and stack in a narrow panel.
**Exit split** keeps the tabs open.

**Task details** starts closed. Flexible remembers the last choice in the browser.
An explicit choice in a conversation takes precedence until the next reload.
The panel has three collapsible sections, all derived
from the thread's own checkpointed messages via
`GET /api/threads/{id}/activity`, so they cover runs nobody watched. Progress and
Context refresh as calls finish. Chat outputs refresh when the turn ends.

- **Progress** -- the model's plan (`TaskCreate`/`TaskUpdate`) as a step
  row and a checklist; a finished step is struck through (the line lifts
  on hover). In the conversation the plan's card shows five steps of a long
  plan, with "Show N more" for the rest.
- **Outputs** shows the files handed over with `SendUserFile` and files the person
  named. Without a handoff it also lists finished document formats. Workflow runs
  show completed step outputs. Clicking a file opens it in its preview or with
  the OS's default app (`POST /api/threads/{id}/files/open`) -- only for
  document/media types, so a script or executable a run wrote is never one
  click from running; those can still be shown in their folder or
  downloaded (`GET /api/threads/{id}/files/download`). Paths resolve
  through the thread's own workspace scope, same as the tools.
- **Context** -- files it read, skills it loaded, MCP connectors and
  built-in tools it used (with counts).

On a scheduled run the panel's header names the task (click for its page)
and shows that run's status.

The ring below the message box shows how much of the model's context window
the thread is using. The web app gets the window size from bundled model
data or uses an estimate. The ring updates as the model reports usage.

Click the ring for a breakdown. It labels estimates and keeps the same
snapshot as ordinary usage reports arrive. Close and reopen it for a fresh
reading. The open breakdown refreshes when compaction replaces a measured
total with an estimate and again when the next measurement arrives.

Click the model pill to switch this thread to a chat model configured in
**Settings → Providers**. Coscribe saves the provider, model and effort together.
After a restart, the thread uses its saved choice if the model is still
enabled and can load. Otherwise, Coscribe tries the default model.

Use **+** inside the message box to attach a file or photo. Type `/` for
commands. Settings also provides connector and provider options.

- **Slash commands** -- the same autocomplete list that also pops up
  automatically while typing `/` in the message box (fixed commands plus
  every loaded skill); typing a skill's name as `/<skill-name>` works
  exactly as it does in the CLI.
- **Add files or photos** -- images are attached as real multimodal image
  parts the model actually sees -- see `ChatSessionLG.handle_user_message`'s
  `images` parameter -- and a picture attached or pasted from the computer is
  also saved like a file below, so the model can put it in a document. Anything else
  (a `.docx`, a `.pdf`, a plain text file, ...) is uploaded via `POST /api/upload`
  into the conversation's main folder, under `.coscribe/uploads/<kind>/` (images,
  documents, data or other, by extension; a pasted picture in `screenshots/`, named by
  date and time; capped at 25MB, name collisions auto-renamed rather than overwritten;
  decision 0044) and referenced by path in your
  message, so the Coordinator reaches for `Read` on it like any other
  workspace file -- both kinds show up
  as removable chips above the message box while queued.
- **Add connectors** -- a small curated catalog (`office365`; Slack is
  set up by hand in the Custom tab; reading a web page is the built-in
  `WebFetch` tool and using websites is the desktop app's own
  browser, so neither needs a connector) plus a form for any custom MCP server, backed by
  `GET`/`POST /api/mcp/servers` and `DELETE /api/mcp/servers/{name}` in
  `web/app.py`. These are the same stdio MCP servers the CLI's
  `COSCRIBE_MCP_CONFIG_PATH` config file already supports (see below) --
  the panel just reads and writes that file instead of you hand-editing
  JSON, defaulting to `./mcp.json` if you haven't set one. Same
  restart-required caveat as the settings panel: MCP connections are only
  ever made once at process startup.
- **Providers settings tab** includes the [Web search](#web-search) prices and switch.
  The provider list is laid out like Connectors. "Yours" lists the
  providers you added (logo, default model, masked key) and "Discover" the
  presets (`web/provider_catalog.py`), with search; each opens its own page
  with where to get a key and the form that adds it, saves a change (a new
  default model keeps the saved key) or removes it. "Add custom provider"
  takes any other OpenAI-compatible API as a new model prefix. Backed by
  `GET /api/providers/catalog`, `GET`/`POST /api/providers` and
  `DELETE /api/providers/{name}` (`web/routes/settings/providers.py`),
  which read and write the `providers.json` file the
  `COSCRIBE_PROVIDERS_CONFIG_PATH` setting points at (see
  [Custom LLM providers](#custom-llm-providers) above).
- **Appearance** in Settings → General includes Theme (match the system,
  light or dark) and Interface font for menus, panels and conversations.
  Inter is the default when no font is saved. The other choices are Figtree and System.
  The stored value `default` still means Figtree.
  For Chinese text on Windows, Inter uses Microsoft YaHei UI when installed,
  followed by Microsoft YaHei. Figtree prefers Simplified Chinese
  fonts when selected explicitly or when the browser uses Simplified Chinese.
  Inter, Figtree and OpenDyslexic are bundled under the OFL. Motion (follow
  the system, or reduced) and Conversation view (Detailed, every step of a
  turn; or Simple, the reply and, while it works, one status line). Panel
  layout selects Flexible or Tabbed. Applied
  the moment you pick it, and saved as `COSCRIBE_THEME`,
  `COSCRIBE_INTERFACE_FONT`, `COSCRIBE_MOTION`, `COSCRIBE_CONVERSATION_VIEW` and `COSCRIBE_PANEL_LAYOUT` in `.env` --
  the desktop app serves the page from a new port each launch, so browser
  storage wouldn't keep it. Claude's own Anthropic Serif isn't offered: it
  is Anthropic's proprietary typeface and can't be redistributed.
- **Zoom** in the desktop app's Appearance section changes the interface from
  50% to 200%. Hold Ctrl and scroll, or press Ctrl with + or −. Click Reset
  in the temporary zoom indicator or press Ctrl+0 to return to 100%. The app
  remembers the size for the next launch. Browser tabs, the design canvas
  and slide previews keep their own zoom gestures. In the web app, use the
  browser's page zoom.
- **Tools settings tab** -- a read-only list of the built-in tools the
  Coordinator always has access to (file/document/spreadsheet/task/
  memory/subagent, plus Skill-loading tools if any Skills are configured),
  in collapsible categories (collapsed at first, each with its tool
  count), each tool with the first sentence of its description and a
  "requires approval" badge for medium-risk
  tools. Backed by `GET /api/tools`, which builds a real Coordinator agent
  (the same entrypoint `cli.py`/the WebSocket session use) and reads off its
  tool list, so it can never drift out of sync with what the agent actually
  has. Distinct from Connectors (external, MCP) and Providers (which LLMs).

**Sent messages.** Hovering a message you sent shows when you sent it,
**Rewind to here** (takes it and every later turn out of the conversation and
puts its text back in the message box) and **Edit** (sends the changed text as
your latest message instead). Both work on any message after the last
`/compact`; a file written, command run or connector call in the turns taken
out stays done, and the tooltips say so.

**Sessions page.** "View all" under the sidebar's recent conversations opens
every conversation, Active or Archived, searchable by title or workspace.

**Deleting a chat** can also move the files that chat created or uploaded to the Recycle Bin:
the dialog lists them, unchecked at first. Only files the chat itself made and nobody changed
since are offered; one another chat made, read, changed or names is kept
(`conversation/chat_files.py`).

**Export a failed turn** (the conversation's menu) saves one turn that failed or
was stopped as a file you read before saving: how it went, without the
conversation's words beyond what you add (decision 0052). `evals/README.md`
says how it becomes an evaluation task.

The gear icon opens a settings panel that reads and writes `.env` directly
(`GET`/`POST /api/config` in `web/app.py`, using `python-dotenv`'s
`dotenv_values`/`set_key` so unrelated lines and comments are left alone).
Provider API keys are only ever shown masked (last 4 characters) and a
blank field on save means "leave it unchanged," so the real value never
round-trips through the browser. Nothing hot-reloads -- `Settings` and the
provider clients are all built once at process startup -- so saving shows
a "restart required" notice rather than silently doing nothing; that
matches editing `.env` by hand today, it's just safer to do from the UI.
Proxy variables (`HTTPS_PROXY`/`HTTP_PROXY`/`NO_PROXY`) aren't in the
Settings panel, but `.env` works fine for them (see `.env.example`) --
`runtime/dotenv_file.py` loads it with `override=True`, so a `.env` value
win over a stale OS-level proxy already set, the same real corporate-
machine bug that fix was written for. Left out of the panel because a
masked/never-round-tripped text field would be a worse editing experience
for a plain URL than just opening `.env` directly, not because `.env`
doesn't work for it.

Binds to `127.0.0.1` by default; this is a local single-user tool, not
meant to be exposed beyond your own machine.

Replies stream token-by-token (both here and in the CLI) for every
provider uniformly -- anthropic/gemini/openai and any OpenAI-compatible
custom one -- via one shared LangGraph `agent.astream(..., stream_mode=
["messages"])` call (`conversation/session.py`'s `_stream_turn`), not
per-provider vendored code. This wasn't always true: an earlier runtime
had per-provider streaming code that only covered the vendored Gemini
provider, with Anthropic/OpenAI falling back to a single non-streamed
chunk -- see `runtime_lg/README.md` for the full history of the
migration that replaced that runtime with the current one.

## Desktop app

`../office-agent-desktop/` is an Electron shell around this same web UI
-- not a second interface to maintain. It starts `coscribe-web` as a
supervised local subprocess ("sidecar") on a free port and opens a
window pointed directly at it -- see `office-agent-desktop/src/main/
index.ts`'s own module docs for the design. Browser mode (`coscribe-web`
+ a normal browser tab) keeps working completely independently.

This replaced an earlier Tauri shell at the Browser panel native-window
migration's Phase 4 cutover (see `../docs/history/roadmap-through-2026-10-08.md`); that
shell has since been removed.

**Menu** (the ☰ button; shortcuts work without opening it), laid out
like Claude's desktop app:
- **File**: New Session (Ctrl+N), Open File… (the composer's attach
  picker), Open Folder… (Ctrl+Shift+O, adds a folder to the conversation),
  Settings… (Ctrl+,), Close Session (Ctrl+W, back to the new-session
  screen), Exit. The items are carried out by the page; the shell sends
  each as a page event with a user gesture, since Chromium only opens a
  file chooser in response to one.
- **Edit**: Undo, Redo, Cut, Copy, Paste, Delete, Select All, and **Find…**
  (Ctrl+F) / Find Next (F3) / Find Previous (Shift+F3).
- View, Go (Back / Forward), Help.

**Find in page** (Ctrl+F in the desktop app and in a browser tab alike)
opens a small bar under the conversation's header icons: matches in the
chat are highlighted in place with the CSS Custom Highlight API (the
chat's DOM isn't touched, and matches follow a reply as it streams), with
a count, Enter / Shift+Enter or the arrows to step, Escape to close. A
match split across two styles (half of it bold) isn't found.

Two things only matter for the desktop build, not the browser one:
- **`_exit_when_orphaned` (`web/app.py`)**: when the shell sets
  `COSCRIBE_EXIT_WITH_PARENT=1`/`COSCRIBE_PARENT_PID`, the sidecar
  watches that PID and self-exits if it dies abruptly -- defense-in-depth
  alongside the shell's own kill-on-quit. A no-op otherwise.
- **Per-user app-data paths**: `workspace_root`/`state_dir`/`skills_dir`/
  `memory_path` default to paths relative to the process's
  cwd (correct for a terminal-launched server, meaningless for a
  double-clicked app with no natural project directory) -- the desktop
  shell sets each as an explicit `COSCRIBE_*` env var pointed at a
  real per-user directory instead
  (`~/Library/Application Support/coscribe` on macOS,
  `%APPDATA%\coscribe` on Windows; `COSCRIBE_APP_DATA_DIR` overrides it). `.env` loading
  (`runtime/dotenv_file.py`'s `dotenv_path`) falls back to the same directory whenever no
  `./.env` already exists in cwd, so the Settings panel's "paste your API
  key" flow works identically in both modes.

Building/running the desktop app needs its own toolchain (Node only, no
Rust) and its own PyInstaller-frozen copy of `coscribe-web` (**onedir**,
never onefile -- see `office-agent/packaging/coscribe-server.spec`'s
own docstring for the measured startup-latency reason, directly
continuing this project's own import-time work above). See
`office-agent-desktop/`'s own docs for the exact build steps; the short
version is `office-agent-desktop/scripts/stage-sidecar.sh` (builds the
PyInstaller binary and stages it into `resources/sidecar/`) then
`npm start` / `npm run dist:portable` / `npm run dist:nsis` from
`office-agent-desktop/`.

## Test

```bash
pytest
ruff check src tests
mypy src
```

Running the full suite (including `tests/web/`) needs the `web`
extra installed too: `python scripts/install_locked.py --extra dev --extra web`.

Tests do not require an API key or network access — they exercise
configuration loading and tool wiring directly (including `cli.py` and the
web backend, via `typer.testing.CliRunner`/`fastapi.testclient.TestClient`
with a fake LLM client). The actual LLM round-trip needs a real key and is
not covered by automated tests; run it manually to verify end-to-end
behavior.

Before pushing, run `bash scripts/check.sh --fast` (and the tests for what you touched).
CI (`.github/workflows/office-agent-ci.yml`) runs on pull requests to `main`, pushes to `main`,
and nightly. Documentation-only pull requests and documentation-only pushes to `main` run
the documentation checks. Other runs use `bash scripts/check.sh`: a pull request selects
tests or runs the full suite (decision 0059, `scripts/ci_scope.py`); other pushes to `main`
and nightly CI run the full suite. The browser suite runs separately as described in
`../docs/coordination.md`.
