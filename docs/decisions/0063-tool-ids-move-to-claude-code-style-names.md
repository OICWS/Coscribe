# 0063: Tool ids move to Claude Code style names, and an old id keeps working

Status: proposed (2026-12-02, issue #1207; Collins chose to migrate the ids, early, in the
project thread).

## Context
#1202 gave every built-in tool a PascalCase title in Claude Code's style (`read_file` reads as
"Read", `search_files` as "Grep") and kept the ids. Collins decided the ids move too: a plugin
built on the same engine (the project direction's second pillar) is called by other agents,
which know Claude Code's names, and two names per tool are a cost every prompt, skill and
document pays for as long as the product lives. The sooner it moves, the less is stored under
the old ids.

An id is stored in more places than the code: a saved workflow's tool step and an agent step's
tool list, a `.coscribe/settings.json` rule (0048), a checkpointed conversation (the calls the
model made and their results), a recorded eval conversation, and the model's own habits from
skills and earlier turns. Changing the id without a bridge breaks every one of them.

## Decision
- **The ids move to the titles, by family** (#1207 step 2 onward): the files and search tools
  first, then Word, Excel, PowerPoint and PDF, and so on. The bound tool list is still fixed
  and the same for every conversation (0001); a rename changes it once, like adding a tool.
- **An old id never stops working.** `coscribe.tool_titles.RENAMED` maps each old id to the
  current one and keeps it for good. Where a stored name is read, it is passed through
  `current_tool_name`:
  - a workflow, as it is parsed (`workflow_spec`): a tool step's tool and an agent step's
    tools;
  - a `settings.json` rule: it matches a tool by its current id or any old one, wildcards too
    (`former_tool_names`);
  - the history sent to the model: calls and results under an old id are shown under the
    current one (`with_current_tool_names`), so the model is not shown an id it can't call;
  - the model's call: an old id, direct or through `use_tool`, runs the tool under its current
    id, which also covers a recorded eval conversation replayed against new code. Both of these
    hold whether or not tools are deferred;
  - a search for a tool by its old id (`search_tools`), which finds the tool as its current
    id does, since a skill may search by name before it calls;
  - the history replayed to the UI, the side panel's activity (what a conversation made is still
    an output, a tool step of a past run still counts), and the UI's generated title table, which
    carries the old ids too.
  Approvals, hooks and the audit log see the current id, as they see the real one behind
  `use_tool`.
- **This lands before any rename**, with `RENAMED` empty and tests that put an entry in it, so
  each rename PR only adds entries and moves names.
- **Permission rules will take Claude Code's form** (#1207 step 3): `Read(path)` covering Read,
  Grep and Glob, `Edit(path)` covering Edit, Write and MultiEdit. That step narrows 0048, whose
  rules name coscribe's ids only; this record changes nothing there yet.

## Consequences
- A saved workflow keeps the old id on disk until it is saved again; it runs either way.
- A turn interrupted on an approval card under an old id and resumed after the upgrade calls a
  tool the graph no longer has. Its result is LangGraph's "is not a valid tool, try one of [...]",
  which lists the current ids, so the model calls the tool again under its new id and the person
  sees one failed step before it. Not worth a migration of checkpoints.
  The card itself is decided under the new id (`approval_resume.py`), so a question or a task
  draft is shown again and its answer becomes the result, as before the upgrade.
- A connector's tools are named by its server and never renamed.
- A hook command is handed the current id as `tool_name`; one that tests for an old id must be
  changed by whoever wrote it.
- A tool whose id is not a Python name keeps its function name in the code and gets the id
  through `tool_metadata(..., name=...)`.
- `coscribe.tool_titles` is the bottom layer, under `workflow_spec`, which now depends on it.
