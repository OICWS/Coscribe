# Isolate workflow execution and checkpoint replay (#1384)

## Shipped

The workflow engine keeps step policy, routing, retries and progress. Its internal adapter binds a plan to a thread and limit, projects checkpoint state, matches answers to calls and isolates child runs. This preserves the package rule that workflows cannot import runtime_lg and keeps the fixed PDF path independent. Direct application imports of LangGraph fall from 22 to 19 on this branch (four consumers removed, one adapter added). The independent #1484 removes another six.

## Checked

135 baseline tests for paused, resumed, parallel and failed runs passed against 517a13b5 and through the adapter. The expanded run passed 163 tests, including the fixed PDF path, token budgets and tests of added steps. The scheduled web and run-state set passed 51. Ruff, mypy, import boundaries, generated files and ratchet passed.

Fails before: the new runner test injects a failed checkpoint read and checks a stale supplied answer ID against the recorded one. The existing projection test still inspects the raw checkpoint, now through the runner.

Docs checked: docs/office-runtime.md (same checkpoint ownership and recovery semantics)

## Not verified

No live model or packaged Windows client.

## Follow-ups

None.
