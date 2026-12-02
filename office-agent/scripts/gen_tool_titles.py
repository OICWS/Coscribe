"""Writes frontend/src/lib/toolTitles.gen.json from src/coscribe/tool_titles.py.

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

from coscribe.tool_titles import RENAMED, TOOL_TITLES, tool_title  # noqa: E402

OUTPUT = ROOT / "frontend" / "src" / "lib" / "toolTitles.gen.json"
REGENERATE = "python scripts/gen_tool_titles.py"


def render() -> str:
    """JSON rather than TypeScript: it is data, and JSON has no room for a comment, so the
    "generated, do not edit" note lives here and in `check.sh`'s staleness check. An old id
    is in it too, with its tool's title: a conversation saved before a rename still names it."""
    titles = {**TOOL_TITLES, **{old: tool_title(old) for old in RENAMED}}
    return json.dumps(dict(sorted(titles.items())), indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    text = render()
    if "--check" in argv:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
        if current != text:
            print(f"{OUTPUT} is out of date; run `{REGENERATE}`", file=sys.stderr)
            return 1
        return 0
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
