# runtime: the pieces every layer shares (secrets, hooks, tool metadata, provider config)

## Purpose
Owns where secret values live (`secrets.py`: the OS keychain behind `keyring` and publication of
credential-bearing `.env` settings, `secret_store.py`: the global Settings > Secrets, the per-session
choice of which may be used, and the `redactor` that blanks a value in output), lifecycle hooks
(`hooks.py`), the risk metadata every tool carries and the agent definition (`types.py`), custom
provider files (`provider_config.py`), named environments and each chat’s applied settings (`environments.py`, `workspace_revision.py`), a conversation's network setting (`network_access.py`), the proxy setting (`proxy.py`), the `/compact` prompt
(`compaction.py`) and a context-window lookup (`llm_client.py`). Does not own any agent loop,
approval, tool or route: those are `runtime_lg`, `tools` and `web`.

## Public interface
`ToolMetadata.claim_effect` reserves an approved non-read call in `effects.py`. Only the owner records completion. `ToolMetadata.delete_effects` clears one deleted chat, and `ToolMetadata.recorded_replies` reads the replies still held.
Secrets: `store_secret`, `resolve_secret`, `delete_secret`, `harden_file_permissions`,
`env_resolve_secret_for_display`, `resolve_env_keyring_refs`, `EnvSaveError`, `edit_env`.
The secret store includes `SecretStore`, `SessionEnvironments`, `SecretError`,
`KeychainUnavailable`, `keychain_available`, `MIN_VALUE`, `host_allowed`, `placeholders_in`,
`substitute`, `redactor` (and `SecretStore.blank_also` for keys kept elsewhere). Environments: `Environments`, `EnvironmentRefused`, `DEFAULT_ENVIRONMENT`. Network: `NetworkAccess`, `NetworkGuard`, `NetworkError`. Hooks: `empty_hooks_config`, `load_hooks_config`,
`run_hook`. Types: `Agent`, `ToolMetadata`, `tool_metadata`, `get_tool_metadata`, `current_agent` (which agent a tool call runs for; set by the sub-agent runner, and to `SAVED_STEP` for a saved workflow's tool step); `ToolMetadata.observed_revision` lets the guard query the reader’s last snapshot without seeing the mutable store. `ToolMetadata.standing_note` is a note a tool's result carries that compaction and the clearing of old results put back. Other:
`LLMClient`, `load_custom_providers`, `request_headers` (a custom provider's extra headers, kept in its settings under `HEADER_PREFIX`, with OpenCode Go's session header added), `COMPACT_INSTRUCTIONS`; the proxy setting (`proxy.py`):
`configured_proxy`, `ProxySetting`, `ProxyError`, `PROXY_MODES`, `PROXY_ENV_VARS`, `DEFAULT_BYPASS`,
`parse_address`, `proxy_url`, `proxy_env`, `try_connection`, `without_credentials`, and where `.env`
lives and is loaded (`dotenv_file.py`): `dotenv_path`, `app_data_dir`, `prepare_env`.
Callers import these from `coscribe.runtime`, not from a submodule; tests may still reach into
a submodule for a private name or to patch it.

A shared update retains existing chats’ main folders. Only the settings that differ from
the saved workspace need a per-chat copy. Restrictions narrow those copies on write.
Use `for_thread` for effective access and `get` for the shared definition. Commit a new
assignment only after the session can use it.

## Depends on
`coscribe.file_history`, `coscribe.state_files`.

## Invariants
- Only `runtime.secrets` imports the keychain (import contract "Only runtime.secrets talks to
  the OS keychain", checked by `lint-imports`).
- `runtime` never imports LangChain, LangGraph, FastAPI, Starlette or uvicorn (import contracts).
- Global secrets, new or changed built-in provider keys and proxy passwords require a working
  keychain. Preserve legacy values in place. Removing a binding from one `.env` must leave any
  shared record intact. Only discard staging known to be unpublished. Custom provider and connector
  keys still allow an owner-only file fallback (`tests/test_secrets.py`, `tests/test_secret_store.py`).
- `redactor` blanks a stored value (and its common encodings) out of text, best effort
  (`tests/test_secret_redaction_properties.py`), and so every key handed to `SecretStore.blank_also`: a
  connector's credentials (env and header values whose name or shape says so, and a password
  written inside a connection string in its env, headers, arguments or URL) and its sign-in
  tokens, kept for the life of the process (`tests/test_connector_secrets.py`).

## Tests
`tests/test_secrets.py`, `tests/test_secret_store.py`, `tests/test_secret_redaction_properties.py`,
`tests/test_connector_secrets.py`, `tests/test_hooks.py`, `tests/test_provider_config.py`,
`tests/test_proxy.py`, `tests/test_llm_client.py`, `tests/test_network_access.py`, `tests/test_environments.py`; the secrets routes through the server are in
`tests/web/test_settings.py`.

## Verify by hand
The Windows Credential Manager: save a secret in Settings > Secrets, find the entry there, restart
the app and use it; a hook command that runs under the Windows shell.

## Reviewed
2026-12-27 (credential storage for built-in providers and the proxy).
