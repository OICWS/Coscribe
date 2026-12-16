# Custom providers send extra request headers; OpenCode Go gets its session header (shipped)

Why: OpenCode Go answers 400 `MissingSessionID` to a request without an `x-opencode-session`
header (seen on the maintainer's machine, 2026-12-16). Only `evals/run.py` sent it, so neither
the chat nor the Code module could use OpenCode Go.

## Shipped
- A custom provider has an optional list of extra request headers (name and value), under
  Advanced on its Settings page, empty by default. `{session_id}` in a value becomes an id that
  stays the same within a conversation and holds nothing about the person
  (`runtime/provider_config.py`: `provider_session_id`, a uuid5 of the thread id).
- A base URL under `https://opencode.ai/inference/go` gets `x-opencode-session: {session_id}`
  without the person adding it; their own header of the same name replaces it.
- The chat model (all three API formats), the connection check and the model list send them.
  The settings route refuses a header Coscribe sets itself (Authorization and the like), a name
  that isn't a token, a value with a line break and more than 20 headers.
- The Code module: `config_toml` writes `env_http_headers` per provider and `launch_spec` puts
  the values in variables under the key prefix, with one fixed id per state folder for
  `{session_id}` (`codex/provider-session-id`).

## Not verified
- A real request to OpenCode Go, from the chat or the Code module (no key here; the planner runs it).
- Whether OpenCode Go takes Codex's Responses requests: its docs list `/openai/v1/responses`,
  so `wire_api = "responses"` should work, but it was not tried.
- Windows.

## Follow-ups
- An OpenCode Go entry in the provider catalog once its base URL and models are checked live.
- OpenCode asks clients to send a User-Agent that names them; the person can add one as an
  extra header for now.
