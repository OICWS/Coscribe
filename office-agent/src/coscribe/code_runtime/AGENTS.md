# code_runtime: Codex as coscribe's second agent runtime, for code tasks

## Purpose
Owns getting Codex onto the machine (`install.py`: a pinned build fetched on first use, never
bundled; `_pins.py`: the versions and hashes), starting it (`launch.py`: its config and
environment, one shared `codex app-server` per state folder that stops when idle), talking to it
(`client.py`: JSON-RPC over stdio), one conversation's Codex thread (`thread.py`: a turn at a
time), per-task failure accounting (`delegate_failures.py`), the app's handle on all of it
(`service.py`) and the Settings > Code policy (`permissions.py`). Does not own the approval cards
or the decision of what to allow (`conversation/approvals.py`, `runtime_lg/code_agent.py`) or the
settings routes (`web/routes/settings/code.py`).

## Public interface
`CodeService`, `code_service`, `remove_stale_code_sidecars`, `shutdown_code_services` (the app's
handle); `CodexUnavailable`, `codex_model` (installing and picking a model); `CodexThread`,
`CodexEvent`, `ApprovalRequest`, `DelegateFailures`, `shell_script` (driving a thread); `CodePermissions` (the
policy). Callers import these from `coscribe.code_runtime`, not a submodule. Tests still reach into
`client`, `launch` and `install` for fakes and private names (`CodexHost`, `LaunchSpec`,
`config_toml`, `codex_executable`); do not copy that into `src`.

## Depends on
`coscribe`, `coscribe.config`, `coscribe.runtime`, `coscribe.tools`.

## Invariants
- `permissions.py` is an invariant path (`office-agent/CLAUDE.md`): a change to it needs an
  independent review.
- Where the command sandbox is set up and commands are allowed, the thread runs under a
  permission profile in the sandbox's Codex home (`codex_home` is then that home, since the
  sandbox users' passwords live there) with approval policy "never", once the caller has
  approved the task's commands: Codex asks nothing, and
  anything it still asks is declined, since an approved escalation would make the whole disk
  writable (issue #616). Elsewhere the thread runs with no sandbox (`danger-full-access`), so
  nothing holds a command to the folder settings: commands are refused without a card (decision
  0021, `tests/test_code_runtime.py::test_a_command_is_refused_without_asking`), except a plain
  read inside the thread's own folder, which runs without asking; a read outside it is refused
  (same file). There, file changes from Codex's patch tool come back as approvals.
- The commands Codex runs get no variable whose name holds KEY, SECRET or TOKEN, none of the
  keys `launch.py` adds, and the proxy without its user name or password; the conversation's
  variables are set over that (`config_toml`'s `[shell_environment_policy]`, issue #667).
  Codex's own process keeps the full environment, since it reads its key and proxy there.
  A custom provider's extra request headers reach Codex the same way: `config_toml` names them
  under `env_http_headers`, their values sit in variables under the key prefix, so they are not
  in `config.toml` and the commands don't get them.
- A downloaded Codex member or wheel that does not match its pinned sha256 is not installed
  (`tests/test_code_runtime_install.py`).
- A fixed workflow run never reaches this package (import contract, `docs/decisions/0005-code-is-a-second-runtime.md`).
- Only `coscribe.web` knows about HTTP: this package never imports FastAPI, Starlette or uvicorn
  (import contract, `lint-imports`).

## Tests
`tests/test_code_runtime.py`, `tests/test_code_runtime_install.py`, `tests/test_code_agent.py`
(the runtime_lg side), `tests/test_approval_decisions.py` (the policy in the approval table),
`tests/web/test_settings.py` (the Settings > Code routes).

## Verify by hand
On Windows, check first download, plain reads and Manual/Ask edits: Deny leaves the file,
Allow edits it. Ordinary commands stay off; for an exec_command-only model, use the patch
heredoc in `runtime_lg/code_agent.py`, not a quoted multiline argument. Check ten-minute idle
shutdown. `tests/test_windows_real.py` checks real Codex patch approval with a keyless stub API.

## Reviewed
2026-10-13 (first card).
