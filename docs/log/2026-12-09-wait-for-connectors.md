# WaitForMcpServers: wait for connectors still connecting (shipped)

Why: step 7 of #1207. The app stops waiting for its connectors five seconds into startup, so a
conversation that starts while a slow one (a browser, a cold `npx`) is still connecting has no
tool for it, and the model told the person the service was out of reach.

## Shipped
- `conversation/connector_wait.py`: `WaitForMcpServers(timeout_seconds=30)`, deferred, READ tier,
  given wherever `FindConnector` is. It waits, at most two minutes, until the connectors that
  were connecting when it was called are done, and returns which are ready, which failed and
  which are still connecting. A connector's tools can't join the turn running (the tool list is
  fixed for it, decision 0001), so a ready one starts a turn of its own right after, through the
  session's `tell` (`[Connector connected] … finished connecting`), like an offered connector
  the person connects. An unattended run is told it can't load them.
- What "connecting" means, in `web/connector_manager.py`'s `connecting()`: the configured
  connectors while a startup connect that outlasted its wait is still running (until open
  conversations have their tools), one reconnecting after a hung call, and one connecting from
  Settings > Connectors. The catalog directory (`ConnectorDirectory`) gains `connecting`,
  `connected` and `title`.
- The chat's connected note names the connectors waited for ("GitHub and Slack connected.
  Carrying on with your request."); its parsing moved to `chatlog/connectedNote.ts`.
- Checked live on DeepSeek with a test connector that takes 40 seconds to start: asked about the
  weather while it connected, the model looked for a connector, waited, ended its turn, and the
  turn that followed called the connector's tool and answered
  ([screenshot](screenshots/2026-12-09-wait-for-connectors.png)).
- Tests: `tests/test_connector_wait.py` (ready, failed, the timeout and its two-minute cap,
  nothing connecting, an unattended run), `tests/web/test_connectors.py` (the whole path from a
  slow startup connect to the next turn's tool call; `connecting()`), `tests/test_connector_offer.py`,
  `connectedNote.test.ts`.

## Not verified
- On Windows, a slow connector at a real desktop start (the same code path; nothing in it is
  platform-specific).

## Follow-ups
- The connectors a folder keeps (`.coscribe/mcp.json`) are connected before a turn starts, so
  they never show as connecting; nothing to wait for there today.
