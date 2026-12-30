# Route remaining workflow helpers through the graph adapter (#1384)

## Shipped

The five remaining workflow consumers now use the same adapter for added-step thread keys, pauses, transient stores and model replies that stay out of chat. The raw replies still carry usage metadata. Direct LangGraph imports fall from 13 application files to 8, including five inside runtime_lg. The three remaining outside are cli.py, web/app.py and workflows/graph_runner.py.

## Checked

Architecture tier. The same 88 tests passed on 7633bf6c and in the expanded 148-test run after migration. Fake model runs cover drafts and revisions, pauses and budget decisions. A failed download followed by an approved fallback retains the original child thread prefix. An injected model timeout propagates without enabling the parent stream. Backend fast checks passed.

Docs checked: docs/office-runtime.md (checkpoint ownership and the stage 3 executor contract are unchanged)

## Not verified

Live providers and Windows desktop.

## Follow-ups

None.
