"""Writes frontend/src/lib/toolTitles.gen.ts from src/coscribe/tool_titles.py.

    python scripts/gen_tool_titles_ts.py            # rewrite the file
    python scripts/gen_tool_titles_ts.py --check    # exit 1 if the checked-in file is stale

The UI labels a tool synchronously in many places, so it carries its own copy of the table
rather than waiting on /api/tools; generating it keeps the two from drifting.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from coscribe.tool_titles import TOOL_TITLES  # noqa: E402

OUTPUT = ROOT / "frontend" / "src" / "lib" / "toolTitles.gen.ts"
REGENERATE = "python scripts/gen_tool_titles_ts.py"


def render() -> str:
    lines = [
        "// Generated from src/coscribe/tool_titles.py -- do not edit.",
        f"// Regenerate with `{REGENERATE}` (from office-agent/).",
        "",
        "export const TOOL_TITLES: Readonly<Record<string, string>> = {",
    ]
    lines += [f"  {name}: {json.dumps(title)}," for name, title in sorted(TOOL_TITLES.items())]
    lines += ["};", ""]
    return "\n".join(lines)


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
