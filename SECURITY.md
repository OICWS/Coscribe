# Security

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's **Report a vulnerability**
button on the repository's Security tab (private vulnerability reporting), or,
if it is not available, contact the maintainer [@OICWS](https://github.com/OICWS)
through their GitHub profile. Say what you found, how to reproduce it and what
it affects. You will get an answer as soon as the maintainer can give one.

## What the project does and does not promise

coscribe runs on your own computer.

- **Scripts run in a Windows sandbox, where it works** (decisions 0021, 0022). Python and
  Node scripts the assistant writes run in an AppContainer that reaches only the conversation's
  own folders (read-write folders without delete), a scratch folder of coscribe's own for its
  temporary files (with delete, decision 0056), its own read-only script inputs and the
  interpreter. A self-test on each machine
  decides whether it is used; where it fails, scripts are off unless you let a conversation run
  them without isolation, a choice that is recorded. Command lines run in Codex's Windows sandbox
  where Settings set it up: they write only the conversation's read-write folders, have network
  only when the conversation's workspace allows it, and your private folders are hidden by
  default. Elsewhere a command runs as you, and only after you allowed that and approve each one,
  or, in Auto mode or a scheduled task set to "Automatically approve", after its reviewer
  model allowed it (decision 0062); there a command that only reads, such as `dir`, runs
  without the reviewer, and one that would wipe a drive or switch off Defender is refused
  (decision 0065). The reviewer judges by fixed office rules, and an action that changes
  coscribe's own approval settings or moves credentials goes to you on a card whatever the
  conversation says (decision 0066). A web page read or search whose address carries what it
  read from your files goes to the reviewer too (decision 0067). In Auto mode, deleting or
  moving a file the conversation didn't create asks you, not the reviewer, and no file tool
  deletes, moves or replaces the `~$` lock file Word, Excel or PowerPoint keeps for an open document
  (decision 0073).
- **Scoped Office edits by RunPython and RunNode** always require Windows isolation, even in
  conversations allowed to run ordinary scripts without it. The script works offline on a
  private copy. The host checks the requested values and the changes the format engine can
  model before saving the one approved document.
- **Without an edit target**, RunPython and RunNode can create files. In Windows isolation the
  host opens existing workspace XLSX, PPTX, DOCX and PDF files for shared reading only. This
  also blocks other writers while the script runs, including after a background handoff.
  If another writer prevents protection, the run is refused. This covers the workspace at launch,
  not extra folders or files created later. Outside isolation the host reports changed documents
  as unverified. A digest comparison cannot tell who wrote them or undo a change.
- **A workspace's deny or ask rule on `Read`** holds in every file tool of coscribe, also for the
  source of a copy, a move or a conversion and for a file you attach (decision 0106). Scripts,
  commands, the code agent and connectors open files themselves and are not covered: deny those
  tools by name, or keep the file out of the workspace.
- **Bypass mode** runs every action without asking. It is off the mode menu until you turn on
  "Allow bypass permissions mode" in Settings › General; hooks, exec policy's forbidden rules, the
  workspace's deny and ask rules and the sandbox still hold, and the audit log keeps every call.
  A scheduled task set to "Never ask" is the same, behind the same setting; while it is off the
  task runs as "Automatically approve".
- **What the sandbox does not cover.** Off Windows, and in a conversation let out of isolation,
  code runs as you and can read any file you can and use the network. coscribe's own process and
  its built-in tools (file tools, Office, the web tools) run as you and keep to the folder
  settings themselves. A script you approve can do anything inside the folders it was given, and
  prompt injection is not removed: the approval prompts and permission modes stay, and the aim is
  the least access plus your approval.
- **Packages for scripts** are installed only by you: from Settings, or from a card in the chat
  when a script needs one (decision 0057), which no permission mode answers for you. pip or npm
  then runs as you, outside the sandbox, with your own environment variables (a mirror or proxy
  you set applies) and the package's own install code.
- **Secrets** (provider keys, connector tokens, the global secrets): values go
  to the operating system's keychain where there is one. New or changed built-in
  provider keys and proxy passwords require a working keychain. Existing values
  stay readable in place. Removing a setting from one project can leave a protected
  entry in the keychain because another project may still use it. The promise is that
  the *model* cannot see a value in its tool output, the transcript, approval
  cards or logs. It is **not** a promise against code that goes digging, since
  such code runs as you and could read the keychain itself. Redaction of
  responses covers common encodings only, and a host you allow a secret to be
  sent to could echo it back. A saved login's password is typed into a page only
  when that page is https on one of the login's sites (decision 0064), and the
  page itself can read what is typed there, as it can for anything you type.
- **The built-in browser** (desktop app) uses the sign-ins kept in its own profile, separate
  from your everyday browser. Each site has a level in the conversation's workspace (decision
  0050): a site set to "Use without asking" gets no prompt, one set to "Not in the browser" is
  refused, and any other site is asked about the first time. The level is checked before each
  address a step's page goes to, redirects and links included (decision 0104). Clicking, typing and uploading are
  approved like other actions with outside effects; a page's text is outside content.
- **Connectors** sign in through the service's own page in your browser; their
  tokens are kept in the keychain (or a 0600 file when there is none).
- **A task that starts on something new in a connector** (decision 0039) asks that connector by
  itself every few minutes, with no one watching. It asks only a tool the connector marks
  read-only, or one you confirmed in the task form, and never one blocked in Settings; each check
  that found something is in the audit log. What comes back is outside content, and the runs it
  starts keep the task's permissions and autonomy.
- **A task that starts on an event a program sends** (decision 0040) has a listener of its own on
  127.0.0.1 (port 8790 by default), on only while such a task is on. A program must send the
  task's key, a random 32-byte value kept in the keychain and checked by its hash; a request from
  a web page (with an `Origin` header) is refused. Events are limited per task (3 runs at once, 30
  an hour by default and at most 120), each is in the audit log by size and outcome, and the event is outside content: the
  run keeps the task's permissions and autonomy. While no such task is on, the port is free, and
  another program on the machine could take it and read the keys senders send to it.
- **A record of how each turn went** (decision 0045) is kept in `turns.jsonl` in coscribe's
  state folder: the model, the time taken, how it ended, token counts and each tool's calls and
  errors. It holds no message text, tool arguments or results, only the first 300 characters of
  a tool's error (which can name a file's path), with known secret formats removed. The app never
  sends it anywhere. One failed turn can leave only as a file the person saves from a
  conversation's menu, after seeing all of it (decision 0052): the turn's numbers and the start of
  its tool errors, without the conversation's id, with the home folder written as `~`.
- **Steps a run adds when a step fails** (decision 0042, only for a task at proactive or above)
  are planned by a model from content that may come from outside. They hold only tool, model and
  check steps, every value they write must already be in the task or the loop's item, and each
  tool that does more than read waits for your yes, even with no one watching. They are kept
  only when you save them.
- **A workspace folder's own settings and connectors** (`.coscribe/settings.json` and
  `mcp.json`, decision 0048) are written by whoever can write the folder, so nothing reads them
  until you accept the folder, and a change waits for you again. Meanwhile the deny and ask rules of
  a `settings.json` that is as you accepted it still hold (decision 0107). Its rules never allow a call
  that leaves the machine, and its connectors get none of your sign-ins, secrets or proxy
  credentials, and every one of their calls asks. Its `env` reaches scripts and commands as
  names and text only: never a variable that loads code, picks a program or routes traffic
  (`PATH`, the proxies and certificates, `PYTHON*`, `NODE_*` and the like), and a
  `{{secret:NAME}}` in it stays as written. The file tools refuse to write these files.
- **The standalone MCP server** (`coscribe-mcp`) reaches only the folder given as `--root`,
  and refuses paths and links outside that folder and hard-linked files. Keep
  the shared tree under your control during use. Changing links or folders
  during a call can invalidate a path check. Only local stdio can build a deck,
  export a Dashboard or write edited copies of presentations, Word documents
  and Excel workbooks in the shared folder. The client that starts the server
  chooses the folder. Over HTTP it listens on 127.0.0.1, only reads, and needs the bearer token
  set in `COSCRIBE_MCP_TOKEN`; anyone with that token reads the whole folder.
- **Skills and connectors from elsewhere** run with the access you give them;
  read what you add.

## Supported versions

Only the latest `main` is maintained.
