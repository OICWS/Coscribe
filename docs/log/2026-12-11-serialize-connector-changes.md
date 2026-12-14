# Serialize changes to each connector (shipped)

Retry and automatic reconnect could both open a session for one name. Remove could
also finish while a reconnect was still opening a session and leave its tools live
([#1355](https://github.com/OICWS/Coscribe/issues/1355)).

## Shipped

- ConnectorManager holds one asyncio lock per name. Add, Retry, version changes and
  Remove keep the lock through the saved configuration change and session refresh.
  A waiting Retry reads the configuration after acquiring the lock.
- A manual change supersedes queued automatic reconnects. A late failure from a
  replaced connection cannot trigger a reconnect of its replacement.
- Fake MCP connections pause inside connect so tests can overlap Settings requests
  and check that different names still connect concurrently.

## How it was checked

The six race tests in `tests/web/test_connectors.py` use the real connector
routes and a fake MCP service. On main at `fa4dd73c`, five failed and the
parallel connection test passed. All six passed on the branch in five
consecutive runs. The connector, OpenAPI and document freshness tests passed
together (57 tests).

## Not verified

- A real MCP service, browser sign-in and the Windows desktop app.

## Follow-ups

- None.
