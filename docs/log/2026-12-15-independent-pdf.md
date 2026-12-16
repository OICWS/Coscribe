# Run fixed PDF checks without LangGraph (#1384)

## Shipped

PdfCheck accepts only a new manual run of the exact saved sequence of PDF reads and page checks. It shares admission, step records, terminal status and reporting with scheduled runs. Existing dispatch and paused checkpoints stay with the graph executor. A dedicated CI job omits LangGraph and its checkpoint packages and asserts that no LangGraph module is present.

## Checked

Ran the clean CI commands locally with Python 3.11 and the frozen lock. All three cases passed without LangGraph. With LangGraph installed, separate copies gave matching persisted steps, activity, status, errors and reports on success, a missing page and cancellation during the second read. Source bytes were unchanged. The prior paused agent resumed on its original checkpoints and wrote once. 75 focused checks including scheduled runs and module cards passed across the runs. Backend fast checks passed after shortening the card and moving assertions into the tests.

## Not verified

Windows packaging, live models and general workflow execution without LangGraph.

## Follow-ups

None.
