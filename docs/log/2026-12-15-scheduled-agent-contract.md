# Let the scheduled step authorize agent proposals (#1384)

## Shipped

The versioned request carries the step, rendered task, limits, fields and attempt key. The workflow accepts matching answers, authorizes calls and validates typed reports. The adapter owns messages, checkpoint replay and graph decisions. Direct LangGraph imports remain at 26 application files under `office-agent/src/coscribe` (26 on main). The step dropped its LangChain message import.

## Checked

Recorded fake-model runs on f2c5cfa9 and replayed the same scripts on this branch. Plain returned `a=1`. Failure returned no values, retry completed with `ok`. Approval paused before Write and resumed with one write and one tool call. The serialized pre-change memory checkpoint also resumed with one write. Injected a previous attempt's reply and verified no values escaped. Both workflow agent test files passed (56 tests), as did the backend fast checks.

## Not verified

Live providers, other consumers and an installation without LangGraph.

## Follow-ups

None.
