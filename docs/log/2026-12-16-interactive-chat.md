# Run interactive chat through the turn adapter (#1384)

## Shipped

The conversation binds the existing instructions, call limit and compaction threshold, sends typed input or keyed answers and keeps decisions, hooks and draft display. The adapter handles messages, streaming, pauses, usage and stopped checkpoints. Each pass has its own run ID. Direct LangGraph imports fall from 25 application files to 22 by AST count (conversation 6, workflows 9, runtime_lg 5, CLI 1, web 1).

## Checked

Replayed plain chat, a tool with live usage, approval and answer, Stop and automatic compaction against 1800f77a and the adapter with the same fake models. All five passed on both. Web, CLI and agent tests gave 756 passed, two skipped and one missing Excel preview in the parallel run. The unchanged preview test passed alone on both versions with LibreOffice concurrency limited to two. The focused trace, draft and approval run passed 219 tests. Ruff, mypy, import boundaries, generated files and the ratchet passed.

Fails before: the new two-pause test calls the interactive runner absent on main. It checks independent answers, reverse result order, attempt IDs and usage.

Docs checked: docs/office-runtime.md (interactive boundary and import count updated)

## Not verified

No live provider, packaged client or browser E2E. Chat still uses LangGraph.

## Follow-ups

None.
