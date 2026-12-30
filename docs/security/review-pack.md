# Security review pack

What the quarterly human security review (decision 0009) reads. Every row names the code, the
decision that explains it and the test that guards it, so the reviewer can start from the test
and see what would break. Facts here were checked against the code on 2026-10-17, and section 4's listeners again on
2026-12-20; a row whose test is missing says so.

## 1. Invariant paths

`CODEOWNERS` lists these; a change to one needs an independent review that is posted on the PR.

| Path | What it holds | Guarded by |
|---|---|---|
| `office-agent/src/coscribe/runtime/secrets.py`, `secret_store.py` | keychain access, secret names and allowed hosts | `tests/test_secrets.py`, `tests/test_secret_store.py`, `tests/test_secret_redaction_properties.py`, `tests/test_connector_secrets.py`; mutation testing (`.github/workflows/mutation.yml`, `scripts/mutation.py`) |
| `office-agent/src/coscribe/runtime_lg/tool_deferral.py` | the fixed, cached tool list and `ToolSearch` / `UseTool` | `tests/test_tool_deferral.py`, `tests/test_tool_schema_snapshot.py` |
| `office-agent/src/coscribe/runtime_lg/mcp_oauth.py` | connector sign-in, the loopback callback | `tests/web/test_connectors.py` (the OAuth flows against `tests/oauth_mcp_server.py`) |
| `office-agent/src/coscribe/code_runtime/permissions.py` | what Codex may do without asking | `tests/test_code_permissions.py` |
| `office-agent/src/coscribe/coordinator.py` | the instructions and the core tool names | `tests/test_tool_schema_snapshot.py` |
| anything that opens a listener | see section 4 | `tests/test_web_routes.py` |

## 2. The approval decision

`office-agent/src/coscribe/conversation/approvals.py` decides, for each tool call, whether it
runs, is refused or waits for a person. The precedence is one table, `ROWS` in
`tests/test_approval_decisions.py`, and every row is run against the real decision code. In order:

1. A stop request refuses everything and logs nothing.
2. A hook veto (`PreToolUse`) refuses, even a tool that is not gated, a pre-approved one or a run
   that skips approval.
3. A tool that is not gated runs, in plan mode too, unless the workspace's accepted settings hold a
   file it names back from reading: `deny` refuses, `ask` asks (decision 0106,
   `conversation/read_rules.py`). The file tools check every file they open against the same rules.
4. Plan mode refuses every gated call; standing approvals and Accept Edits do not lift it.
   Before it, a file-writing tool whose switch is off in Settings › Capabilities ("Create and edit
   files", "Artifacts") is refused without asking anyone, logged as `capability_off`
   (`conversation/capability_guard.py`, tested beside the table).
   While a write-capable foreground delegate continues after a follow-up, that guard
   also refuses competing parent file changes and commands before any standing approval
   (`delegate_active`, `tests/test_foreground_delegate_detach.py`). The original task
   still goes through its own approval checks.
5. An exec policy rule `forbidden` refuses a script, whichever tool runs it, before plan mode is
   read; `allow` approves a RunPython or RunNode script (not in plan mode) and works unattended;
   `prompt` and rules for other tools change nothing.
   After it, the `permissions` of the workspace's accepted `.coscribe/settings.json` (decision
   0048, `conversation/workspace_permissions.py`): `deny` refuses before plan mode is read, `ask`
   asks even under a standing approval, `allow` approves (not in plan mode, and never a command
   only the person may approve); a file not accepted changes nothing. While something else in the
   folder waits for the person, an accepted file's `deny` and `ask` hold (decision 0107). Logged as
   `workspace_settings`.
6. A standing approval (`preapproved`) approves any risk tier and is logged as such.
7. Accept Edits approves local writes only; scripts and external actions still ask. Auto mode
   lets a file or document edit through without its reviewer the same way (`auto_mode_edit`),
   but not a delete or a move of a file, nor another local change, nor one that replaces a
   file the conversation didn't write or writes a script file. Ahead of the reviewer, a command
   that only reads runs (`static_allow`) and one that would wreck the computer is refused
   (`static_refuse`), with no model (`conversation/static_gate.py`, decision 0065). A web read,
   never gated otherwise, goes to the reviewer when its address carries what the conversation
   read from the person's files or accounts (`conversation/provenance.py`, decision 0067).
   A delete, or a move of a file, the conversation didn't create goes to the person's card,
   not the reviewer (verdict `person`), and no file tool deletes, moves or replaces a `~$`
   Office lock file in any mode (`tools/_workspace.py`, decision 0073).
8. A scheduled run's approval mode (decision 0062): `skip` approves every tier, as Bypass mode
   does, only while Settings allows Bypass mode, and runs as `auto` otherwise; `auto` approves
   local writes and hands scripts, connectors and commands to Auto mode's reviewer, weighed
   against the task as saved: its prompt without the notes runs wrote, or a high or full agent
   step's goal (never a value an earlier step brought in); the Bypass setting is read per call; an unattended run that would ask refuses instead of waiting.
9. Anything else asks the person, and refuses when nobody can answer.

Every decision is written to the audit log (`runtime_lg/audit.py`, `tests/test_audit_log.py`) with
its reason. Auto mode adds a reviewer model (`runtime_lg/auto_review.py`), which judges by the office rules in
`runtime_lg/review_rules.py` in two stages and puts an adversarial rule's action to the person
(decision 0066); its three-blocks-in-a-row
rule falls back to asking, and so does a reviewer that gives no verdict it can read after two tries
and one of the conversation's own model. Risk tiers (`READ`, `WRITE_LOCAL`, `EXEC`, `EXTERNAL`) come from tool
metadata, so a new tool without one is not gated: check this on every new tool.

## 3. How secrets flow

Decision 0003. A secret is a name, a value in the OS keychain and the hosts it may be sent to.

- Stored: only in the keychain; no keychain means no save (`runtime/secret_store.py`).
- Used: the model writes `{{secret:NAME}}` in `HttpRequest`; the value is substituted after the
  call, for an allowed host, over https, without following redirects
  (`tools/web/http_request.py`, `tests/test_http_request.py`). A saved login's password (a secret
  with a user name, decision 0064) goes only through `Type` as its whole text, sent to the
  desktop app with the login's hosts; every other browser tool refuses a placeholder
  (`tools/web/browser.py`, `tests/test_saved_logins.py`).
- Hidden: every stored value and its common encodings are blanked from every tool result at the
  outermost middleware, before the model, transcript, UI or audit log read it
  (`tests/test_secret_redaction_properties.py`). So is every env and header value a connector is
  started with whose name or shape says it is a credential, a password written inside a connection
  string in its env, headers, arguments or URL (`user:password@`, `Password=...`, `--password x`),
  and a hosted connector's sign-in tokens, old ones included (`blank_also`,
  `tests/test_connector_secrets.py`).
- Never given: scripts and Codex receive no value; `HttpRequest` is not given to the code module.
- Names, hosts and a login's user name reach the model through `ListSecrets`, never a tool schema
  or the system prompt.

The promise is the narrow one in `SECURITY.md`: the model cannot see a value. Code that digs, an
allowed host that echoes a value back, and encodings the redaction does not know are outside it.

## 4. Listeners and who may reach them

| Listener | Binds | Opened by | Check |
|---|---|---|---|
| The web server and the chat and browser sockets | `127.0.0.1`, port 8000 by default (the desktop shell picks a free port, `office-agent-desktop/src/main/paths.ts`) | `web/app.py` | `tests/test_web_routes.py` pins the routes; `Host` and `Origin` must name this machine (`web/local_guard.py`, `tests/web/test_local_guard.py`); a WebSocket and any request that changes state also carry the launch token (`tests/web/test_launch_token.py`) |
| The connector sign-in callback | `localhost`, one fixed port, only during a sign-in | `runtime_lg/mcp_oauth.py` | the callback tests in `tests/web/test_connectors.py` |
| The in-app browser's debugging port | loopback, a port Chromium picks (`--remote-debugging-port=0`) | `web/browser_panel.py` | `tests/test_browser_panel.py` |
| The desktop shell's background-event stream | the same server, `/internal/` | `web/routes/internal.py` | no auth beyond being reachable, as the file says |
| The event listener for tasks a program starts (decision 0040) | `127.0.0.1`, port 8790 by default, only while such a task is on | `web/webhook_listener.py` | the task's key, checked by its hash; a request with an `Origin` header is refused; over the per-task limits it answers 429 (`tests/web/test_webhook.py`) |
| The standalone `coscribe-mcp` server over Streamable HTTP | `127.0.0.1`, port 8765 by default, only when started with HTTP | `packages/coscribe-mcp/src/coscribe_mcp/server.py` | the bearer token in `COSCRIBE_MCP_TOKEN`; read-only (`packages/coscribe-mcp/tests/test_server.py`) |

Every request and WebSocket handshake passes `LocalOnlyGuard` (`web/local_guard.py`) first. The
`Host` must be `localhost`, `127.0.0.1` or `::1` (or a name in `COSCRIBE_ALLOWED_HOSTS`, which
`coscribe-web` fills from a non-loopback `--host`; names only, ports are ignored), which stops a rebound hostname. A browser-sent
`Origin` must name one of those hosts on any port, which stops a cross-site page; a request without
an `Origin` (the CLI, the desktop shell, scripts) passes, unless the browser says `Sec-Fetch-Site: cross-site`. Odd forms (userinfo, backslashes, a bad port, a second `Host` or `Origin` header) are refused. A refused handshake is closed with 1008
before it is accepted.

A page served from *another loopback port* passes both checks (`localhost:5173` is loopback), so each
launch also makes a random token (`COSCRIBE_LAUNCH_TOKEN` fixes one for a dev setup). The app's own
page is served with it in a `<meta>`; its scripts send it as `x-coscribe-token` on every request that
is not a read, and as `?token=` on a WebSocket, which cannot set a header. A page on another port
cannot read the token (no CORS headers) and cannot send the header without a preflight the app
refuses. Reads need no token, so images, downloads and iframes keep working. Some GETs do start things (a
session and its `SessionStart` hooks, a package environment, `npm view`), so a browser GET that
says `Sec-Fetch-Site: same-site` or `cross-site` is refused; a browser that sends no such header
is not covered. `test_every_get_route_has_been_read_for_side_effects` also fails on any GET route
not read by a person. The one GET that does change state is the connector
sign-in callback, which is a cross-site navigation by nature and carries the sign-in's own `state`.
The desktop app's browser-host routes keep their own token. Not covered: any local process, which can read the page, or
send whatever headers it likes.

Text the model reads (files, pages, messages from other conversations) is covered in
[`prompt-injection.md`](prompt-injection.md).

### Optional desktop update notice

An explicitly stable Windows bundle with matching desktop/server version and
channel may make one bounded, unauthenticated GET to
`https://api.github.com/repos/OICWS/Coscribe/releases?per_page=100` after launch
(`web/routes/settings/updates.py`). The saved update switch defaults on and can
disable this request; unknown/legacy/preview builds and damaged or unreadable
config never make it. Launcher identity is captured before editable .env loads.
The check uses the same active saved proxy as the running
server. Its request has a fixed product user agent and metadata accept header,
with no account, version, chat, file name, installation identifier, cookie or
provider key. Proxy authentication, when configured, belongs to that proxy,
not the release host. No redirects, binary downloads or installation. Only
ordered published versions are compared; release notes remain plain text.
The native silent notice can be suppressed by the notification setting, and
its link opens the project's fixed release page only after a person's click.
`tests/test_desktop_updates.py` records the synthetic request and failure paths.

## 5. The script sandbox and what it leaves out (decisions 0002, 0021, 0022)

- On Windows, where the machine's self-test passed, scripts and Node scripts run in an
  AppContainer holding only the conversation's folders (`tools/exec/isolation.py`,
  `tests/test_isolation.py`, its container tests in the Windows CI job); where it failed,
  scripts are refused unless the person lets the conversation run without isolation, which is
  audited. Command lines run in Codex's Windows sandbox where Settings set it up
  (`tools/exec/command_sandbox.py`, the real sandbox in `tests/test_windows_real.py`); otherwise
  only once the person allowed commands without it, and each is approved.
- A scoped RunPython or RunNode edit requires AppContainer isolation. Node must
  also support filesystem permissions. The script receives a per-run
  `script-edits` folder for the working copy and TEMP, with no workspace or network
  grant. A probe checks write access to the live target. A Windows job contains the
  process tree until exit. The host alone can publish a verified candidate through
  `SingleFileCommit` (see `tests/test_script_edits.py`).
- Ordinary contained runs have writable TEMP in `script-scratch` (decision 0056). Sources, wrappers,
  guard configuration and executable probes are staged separately in `script-inputs`, with a
  read grant for the individual run folder. A contained run cannot read or overwrite
  the inputs of another run through the scratch or runtime grants.
- Off Windows and outside the container, code runs as the user. The folder guard
  (`tools/exec/script_guard.py`, `tests/test_script_guard.py`) then catches mistakes and is not a
  boundary; the UI and docs must not promise more.
- Gating is by risk tier and permission mode (section 2), plus the exec policy
  (`runtime_lg/exec_policy.py`, `tests/test_exec_policy.py`).
- Workflows are lists of steps: saving is the consent, and a site or folder outside what
  `workflows/permissions.py` lists stops a run (`tests/test_workflow_permissions.py`). Saving
  doesn't answer for the person's own rules: a hook veto, a `forbidden` script rule or a workspace
  `deny` stops a step and a workspace `ask` waits for them (`workflows/person_rules.py`, decision
  0103, `tests/test_workflow_person_rules.py`, `tests/web/test_workflow_rules.py`).
  `workflows` imports no agent runtime (import contract, `pyproject.toml`); an agent step
  (decision 0028) runs through a runner `conversation` injects (`runtime_lg/workflow_agent.py`,
  `tests/test_workflow_agent_runner.py`), where every call it makes is decided: a bounded one
  that calls outside its tools, folders or sites stops for a person. The only extra
  permission is an explicit task settings edit for one top-level step and one workspace
  text report. `workflows/step_write.py` checks the local account, task and step version,
  workspace grants, resolved file and overwrite policy on each future run. A denial,
  a hook veto or a mandatory confirmation takes priority. See `tests/test_workflow_step_write.py`.
  A step that reads outside content may only make READ calls
  unless marked trusted (`workflows/agent_step.py`, `tests/test_workflow_agent_step.py`). A
  failed step's message counts as outside content, and the steps after a failed run never wait
  for a person: what would ask is refused (decision 0032, `tests/test_workflow_failures.py`). A
  step that runs another task runs it under that task's own approval mode, and the caller's run
  may use only what the called task's steps name or were allowed (`permissions.allowed_to_run`,
  decision 0035, `tests/test_workflow_run_task.py`). The code module never runs in a workflow
  (decision 0005).
- Connector tools are gated by their own permissions (`tools/connector_permissions.py`,
  `tests/test_connector_permissions.py`); a connector signs in once in the user's browser
  (decision 0004) and its tokens go through `runtime/secrets.py`.

## 6. What a reviewer should do with this

1. Run `bash scripts/check.sh` and the tests named above on a clean checkout.
2. Break one row of each section on purpose (flip a precedence in `approvals.py`, let a secret
   through the redaction, drop the host check) and see the named test fail.
3. Read the audit log of a real week (`runtime_lg/audit.py` writes it under the state directory).
