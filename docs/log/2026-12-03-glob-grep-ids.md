# The first renamed tool ids: Glob and Grep (shipped)

Why: #1207 step 2, the first family. Decision 0063 moves the tool ids to their Claude Code style
titles; the bridge that keeps an old id working shipped first (#1208).

## Shipped
- `list_files` is now `Glob` and `search_files` is `Grep`, for the model, the approvals, hooks
  and the audit log. Both old ids are in `RENAMED`, so saved workflows, `settings.json` rules,
  past conversations and the recorded eval tapes (which still say `list_files`) keep working.
- `tool_metadata(..., name=...)` gives a tool an id that is not its Python function's name.
- The eval replay compares a tape's calls under current ids.
- The coordinator's prompt, the reviewer's and evidence sub-agents' tool lists, the workflow
  read tools and the UI's activity phrases use the new ids.

## Not verified
- On Windows (no platform-specific code). A real model run: the bound tool list changed once,
  which costs one cache miss per conversation.

## Follow-ups
- The other families, in `docs/plan.md`. Grep and Glob's own arguments (Claude Code's
  `pattern`, `glob`, `output_mode`) are #1207 step 4.
