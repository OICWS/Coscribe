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

With the new tests and the Python sources from main at `4460187c`, the parallel
case passed and the five race regressions failed.

```text
$ python -m pytest -q tests/test_connector_serialization.py --tb=line
=========================== short test summary info ============================
FAILED tests/test_connector_serialization.py::test_retry_during_automatic_reconnect
FAILED tests/test_connector_serialization.py::test_remove_during_reconnect_and_queued_retry
FAILED tests/test_connector_serialization.py::test_stale_callbacks_before_and_during_retry_are_superseded
FAILED tests/test_connector_serialization.py::test_late_failure_from_replaced_connection_is_ignored
FAILED tests/test_connector_serialization.py::test_stale_task_skips_retry_that_finished_before_it_ran
5 failed, 1 passed in 2.98s
```

On the branch, `python -m pytest -q tests/test_connector_serialization.py tests/web/test_connectors.py`
passed all 52 tests. `TZ=UTC bash scripts/check.sh --fast` passed. Two frontend date
assertions expect November 18 for a timestamp that falls on November 17 in Denver.

## Not verified

- A real MCP service, browser sign-in and the Windows desktop app.

## Follow-ups

- None.
