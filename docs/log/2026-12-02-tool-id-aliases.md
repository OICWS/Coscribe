# An old tool id keeps working, ahead of the renames (shipped)

Why: #1207 step 1. Collins chose to move the tool ids to the Claude Code style titles of #1202
(decision 0063). Saved workflows, `settings.json` rules, checkpointed conversations and recorded
evals name tools by their ids, so the bridge lands before any id changes.

## Shipped
- `coscribe.tool_titles`: `RENAMED` (old id to current, kept for good; empty for now),
  `current_tool_name` and `former_tool_names`. `tool_title` and the UI's generated title table
  know an old id too.
- A workflow is parsed with its tool steps and agent steps' tools under the current ids.
- A `.coscribe/settings.json` rule matches a tool by its current id or an old one, wildcards
  included.
- The model is shown a past call under the tool's current id, and a call by an old id, direct
  or through `use_tool`, runs the tool (`runtime_lg/tool_deferral.py`). This also covers a
  recorded eval conversation replayed against new code.
- A conversation replayed to the UI names each tool by its current id, and the side panel still
  lists a file written under an old id as an output. Whether a tool writes a file whole is read
  from its title, which the id is moving to, not from a `write_` prefix.
- `search_tools` finds a tool by its old id as by its current one.
- `coscribe.tool_titles` is its own bottom import layer, under `workflow_spec`.

## Not verified
- On Windows (no platform-specific code). Nothing is renamed yet, so the paths run only in the
  tests, with an entry put in `RENAMED`.

## Follow-ups
- #1207 steps 2 to 7, in `docs/plan.md`.
