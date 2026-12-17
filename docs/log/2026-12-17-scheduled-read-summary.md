# A bounded scheduled read can return a summary (#1488 step 4)

The Python preference now also covers a read step with no declared output fields.
Its allowlist, permission checks, attempt journal and model client are unchanged.
LangGraph remains the default. The workflow accepts the final report on both paths.

## Checked

Before the change the scheduled entry chose the graph for a summary even with
Python requested. Both executors now pass the scripted summary tests. These cover
prose, structured completion and assumptions, stopped and malformed verdicts,
a grant revoked during a pause, cancellation, budget continuation and replay.
Switching settings mid-attempt leaves the original executor in charge.

## Not verified

Live model comparison and any change to the default are separate decisions.
