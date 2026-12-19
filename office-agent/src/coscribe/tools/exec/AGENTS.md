# tools.exec: Python and Node script tools, their environments and the folder guard

## Purpose
Owns `RunPython` and `RunNode` (`scripts.py`, `node_scripts.py`), the process they wait on, which goes to the background tasks when the person lets it go, writes mid-turn or it reaches its time limit (`running.py`), the dedicated
Python venv and the npm directory the scripts run in (`script_env.py`, `node_env.py`), the Pythons offered for that venv (`find_python.py`, and coscribe's own Python, downloaded only on request, `own_python.py`) and the
guard that catches a script's mistaken writes outside the conversation's folders
(`script_guard.py`), and the Windows AppContainer that will hold a script to its folders
(`isolation.py`, `_appcontainer.py`; decision 0021), and the command line for Codex's Windows
sandbox that holds a background command to its folders (`command_sandbox.py`, started by
`commands.py`, with the person's private folders hidden by `_private_folders.py`; decision 0022). Does not own the background-command tool (`tools/bookkeeping/background_tasks.py`,
which uses the same environments), the approval policy for scripts (`runtime_lg/exec_policy.py`),
the Settings routes that install packages (`web/routes/settings/environments.py`) or the chat card that installs one (`conversation/package_install.py`, decision 0057).

## Public interface
`build_script_tools`, `build_node_script_tools`, `ensure_script_env`, `ensure_node_env`,
`venv_python`, `child_env`, `resolve_python_command`, the package-install functions
(`install_python_package`, `list_python_packages`, `uninstall_python_package` and the `_node_`
twins), the interpreter overrides (`get_interpreter_override`, `set_interpreter_override`,
`working_interpreters`, `fallbacks_for_platform`), the folder-guard helpers (`suggested_folder`,
`blocked_write`, `refusal_note`, `node_guard_args`, `writable_roots`, `write_python_wrapper`,
`without_guard_warnings`) and `RunPython`, and for letting a running script go on in the background (`running.py`) `RunningCommand`, `Detachable`, `HandOff`, `request_detach`, `stop_commands`, and for the container `Isolation`,
`FolderGrants`, `sweep_folder_grants`, `self_test`, `SelfTest`, `isolation_available`, `isolation_for_scripts`,
`new_scratch_dir`, and for the command sandbox `start_command`, `sandboxed_command`, `sandbox_status`,
`bundled_sandbox`, `sandbox_codex`, `sandbox_mode`, `sandbox_home`, `record_sandbox_setup`, `sandbox_setup_argv`,
`sandbox_uninstall_argv`, `run_as_administrator`, `warm_up_sandbox`, `expect_sandbox`, `code_command_profile`, `code_commands_allowed`, `write_codex_config`, `private_folders`,
`release_private_folders`. Import them from
`coscribe.tools.exec`.

## Depends on
`coscribe.runtime`, `coscribe.tools._files_written`, `coscribe.tools._output_truncation`, `coscribe.tools._revisions`, `coscribe.tools._workspace`, `coscribe.tools._document_commit`, `coscribe.tools._file_locks`, `coscribe.tools.document_files`.

## Invariants
- A script or command started through `tools.exec` starts from `child_env`
  (`env_allowlist.py`): a list of the names Windows and the usual tools need, the proxy
  addresses without a user name or password, then the conversation's variables. Never from
  `os.environ`, which holds the provider keys (issue #667). The container's self-test starts
  its probe the same way. The commands Codex runs in the code module are not covered here
  (part 2 of #667). Package installs (pip and npm, in `script_env.py` and `node_env.py`) are
  not scripts and keep the full environment: a company mirror, registry or proxy set in
  variables (`PIP_INDEX_URL`, `npm_config_registry`) must apply.
- On Windows, where the self-test passed, every script run (the two tools and the background
  ones in `tools/bookkeeping/background_tasks.py`) starts in the AppContainer with only its
  conversation's folders and a read grant on its own script inputs (0021, 0056). Where the self-test failed, `for_scripts` refuses the
  run (`IsolationRefused`) unless the conversation is in `UnisolatedConversations`. Off Windows,
  or so allowed, it runs as the user, and the folder guard is a mistake catcher, not a security
  boundary. Text for the model or the person says which. A command line (the background
  command tool) is never started in the container: cmd can't list folders there, so
  `isolation.start` refuses it. It runs in Codex's sandbox where Settings set it up
  (`sandboxed_command`); otherwise `require_capability` refuses it until the person also allowed
  commands without the sandbox, and approvals then ask the person for each one (decision 0022).
- Without a target, `_script_documents.py` holds existing workspace Office files and PDFs
  read-only until the isolated job exits. Outside isolation, report changed paths as unverified.
- With a path and scope, RunPython and RunNode use the host in `_script_edit.py` and typed
  targets in `_edit_scope.py`. Require Node's filesystem permissions for RunNode.
  Require isolation even with an exception, grant only per-run work
  and TEMP for writes, and keep the run in the foreground. Close its job before verifying
  the private bytes. Only a confirmed `SingleFileCommit` advances the reader's revision.
- A workspace scan is a hint. Only a successful foreground writer can confirm new bytes for a previously read workbook, deck or Word document. Keep the existing observation on failure, handoff or a mismatch.
- Both script tools carry the `EXEC` risk tier; approvals read it.
- Tool schemas are fixed and snapshotted (`tests/tool_schemas/`, one file per tool).
- `RunningCommand` keeps one interface whether or not it runs in the container: the
  background hand-over and Stop use it.
- A folder's grant is recorded in `folder-grants.json` before `icacls` writes it, so an ACE is
  never on a folder without an entry to remove it by. Read-write grants carry no DELETE: a
  container cannot remove or rename the person's files, only a trusted tool can. Only
  private scratch storage (`script-scratch` or a scoped run under `script-edits`) is granted DELETE too (decision 0056). The scripts, wrappers and probes under `script-inputs` get read access only. At each start
  the server takes the grants off folders no longer in Settings or any conversation (`sweep_folder_grants`), and
  the uninstaller takes all of them off (`coscribe-server --revoke-folder-grants`).

## Tests
`tests/test_office_revision_checks.py`, `tests/test_script_edits.py`,
`tests/test_env_allowlist.py`, `tests/test_scripts_tool.py`, `tests/test_node_scripts_tool.py`, `tests/test_script_guard.py`,
`tests/test_script_env.py`, `tests/test_own_python.py`, `tests/test_node_env.py`, `tests/test_env_lock.py`,
`tests/test_isolation.py` (its container tests run in the Windows CI job),
`tests/test_command_sandbox.py` (the real sandbox runs in `tests/test_windows_real.py`).

## Verify by hand
A script run on Windows with no Python or Node installed; a package install from Settings;
the self-test on a standard-user Windows 11 laptop and in a OneDrive folder; setting the command
sandbox up from Settings on a laptop, where Windows asks an administrator.

## Reviewed
2026-12-19 (protection for scripts without a target).
