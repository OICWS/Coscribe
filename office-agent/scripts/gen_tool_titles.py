"""Writes frontend/src/lib/toolTitles.gen.json and toolOrigins.gen.json from
src/coscribe/tool_titles.py.

    python scripts/gen_tool_titles.py            # rewrite the file
    python scripts/gen_tool_titles.py --check    # exit 1 if the checked-in file is stale

The UI labels a tool synchronously in many places, so it carries its own copy of the table
rather than waiting on /api/tools; generating it keeps the two from drifting.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from coscribe.tool_titles import RENAMED, TOOL_TITLES, original_tool_id, tool_title  # noqa: E402

OUTPUT = ROOT / "frontend" / "src" / "lib" / "toolTitles.gen.json"
ORIGINS = OUTPUT.with_name("toolOrigins.gen.json")
REGENERATE = "python scripts/gen_tool_titles.py"


def render() -> str:
    """JSON rather than TypeScript: it is data, and JSON has no room for a comment, so the
    "generated, do not edit" note lives here and in `check.sh`'s staleness check. An old id
    is in it too, with its tool's title: a conversation saved before a rename still names it."""
    titles = {**TOOL_TITLES, **{old: tool_title(old) for old in RENAMED}}
    return json.dumps(dict(sorted(titles.items())), indent=2, ensure_ascii=False) + "\n"


def render_origins() -> str:
    """Each renamed tool's original snake_case id, which the UI reads a tool's kind from
    (`original_tool_id`)."""
    origins = {new: original_tool_id(new) for new in set(RENAMED.values())}
    kept = {new: old for new, old in sorted(origins.items()) if old != new}
    return json.dumps(kept, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    stale = False
    for output, text in ((OUTPUT, render()), (ORIGINS, render_origins())):
        if "--check" in argv:
            if (output.read_text(encoding="utf-8") if output.exists() else "") != text:
                print(f"{output} is out of date; run `{REGENERATE}`", file=sys.stderr)
                stale = True
        else:
            output.write_text(text, encoding="utf-8", newline="\n")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
