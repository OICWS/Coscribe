# Run conversation side jobs through the chat adapter (#1384)

## Shipped

Folder briefs, suggestions, save offers and side questions share the non-streamed model call. The adapter owns history paging, compaction, removal, forks and live workflow state injection. Conversation code retains prompt choices, visibility, approval guards and hooks. Direct LangGraph imports fall from 22 application files to 16 against 517a13b5. None remain in conversation.

## Checked

The same 54 tests passed on main and the branch with fake models, including failed brief generation, failed side answers and task draft recovery. With schema and runner checks 57 passed. The final history and drafting subset with two new tests passed 37. Ruff, mypy, boundaries, generated files and ratchet passed.

Fails before: the new failure injection distinguishes an empty rewind from clearing history through the adapter, which main lacks.

Docs checked: docs/office-runtime.md (the dated audit describes the earlier chat turn milestone)

## Not verified

No live model or packaged Windows client.

## Follow-ups

None.
