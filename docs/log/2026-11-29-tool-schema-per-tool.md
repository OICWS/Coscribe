# The tool schema snapshot is one file per tool, so tool PRs stop conflicting on it (shipped)

Why: `tests/tool_schemas.txt` conflicted on nearly every pull request that touched a tool. Each
of the last six that changed it rewrote the same total line (`registered: 128 tools, ~39769
tokens`), and every one that added a tool also rewrote `search_tools`' line, whose description
carries the index of hidden tools with their counts. Two PRs changing different tools collided
there, had to merge `main` and push, and CI ran again. It could only be regenerated on Python
3.11.

## Shipped
- `tests/tool_schemas/` replaces the file: one `<tool>.txt` per tool (bound or found through
  `search_tools`, risk tier and category, parameters, the full parameter schema's hash, the
  description's size and hash) and
  `_system_prompt.txt`. No file holds a total; `pytest -s tests/test_tool_schema_snapshot.py`
  prints them, and a failure names the files that changed with the totals.
- `search_tools` is pinned without the index of hidden tools appended to its description; the
  test checks instead that every line of the index is a group with its exact count and names
  of hidden tools in it, and nothing else.
- Descriptions are hashed after `inspect.cleandoc` (parameter descriptions with whitespace
  collapsed), so 3.11 and 3.13 write the same snapshot
  (checked: generated on 3.11, passes on 3.13) and the 3.13 skip is gone. Deferred tools now
  list their parameters too.
- `scripts/ci_scope.py` finds the snapshot test by the folder name, `review_pack.py` and
  `CODEOWNERS` name the folder.

## Not verified
- That GitHub stops reporting conflicts: shown only by the next pairs of tool PRs.

## Follow-ups
- `docs/plan.md` is changed by most PRs too and may conflict for the same reason.
