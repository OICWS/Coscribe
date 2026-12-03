"""Draw the README's benchmark score card from docs/scores/scores.toml, in a light and a dark SVG.

GitHub shows an SVG in a README as an image, without web fonts or CSS from the page, so the card
uses the system font stack and one file per colour scheme (the README picks one with <picture>).

    python office-agent/scripts/score_card.py           # rewrite the SVGs
    python office-agent/scripts/score_card.py --check   # exit 1 if they differ from the TOML
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from html import escape
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SCORES = ROOT / "docs" / "scores" / "scores.toml"
OUT = ROOT / "docs" / "scores"

THEMES = {
    "light": {
        "bg": "#fcfcfb",
        "panel": "#ffffff",
        "line": "#e4e2df",
        "frame": "#cfcac4",
        "fg": "#201e1d",
        "fg2": "#4a4644",
        "muted": "#7d7979",
        "accent": "#2a78d6",
        "track": "#ecebe8",
        "gold": "#b8862b",
        "seal": "#f5efe2",
    },
    "dark": {
        "bg": "#161514",
        "panel": "#1e1d1c",
        "line": "#34312f",
        "frame": "#4a4644",
        "fg": "#f1efed",
        "fg2": "#c9c4c0",
        "muted": "#948f8b",
        "accent": "#5b9cf0",
        "track": "#2c2a28",
        "gold": "#d6a84e",
        "seal": "#2a251b",
    },
}
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
WIDTH, HEIGHT = 1000, 300
TILE_W, TILE_GAP, TILE_X, TILE_Y, TILE_H = 306, 15, 26, 90, 158


def _value_width(value: str) -> int:
    # No text measuring in an <img> SVG: approximate the 38px bold digits so the unit sits beside.
    return 10 + sum(11 if ch in ".," else 23 for ch in value)


def render(data: dict[str, Any], theme: dict[str, str]) -> str:
    t = theme
    scores = data["score"]
    if len(scores) != 3:
        raise ValueError("the card lays out exactly three scores")
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
        f'viewBox="0 0 {WIDTH} {HEIGHT}" font-family="{FONT}" role="img" '
        f'aria-label="Office benchmark scores">',
        f'<rect x="1" y="1" width="{WIDTH - 2}" height="{HEIGHT - 2}" rx="14" fill="{t["bg"]}" '
        f'stroke="{t["frame"]}"/>',
        f'<rect x="7" y="7" width="{WIDTH - 14}" height="{HEIGHT - 14}" rx="10" fill="none" '
        f'stroke="{t["gold"]}" stroke-opacity=".55"/>',
        f'<circle cx="52" cy="50" r="19" fill="{t["seal"]}" stroke="{t["gold"]}" '
        'stroke-width="1.5"/>',
        f'<circle cx="52" cy="50" r="14" fill="none" stroke="{t["gold"]}" stroke-dasharray="2 2"/>',
        f'<path d="M46 50 l4 4 l8 -9" fill="none" stroke="{t["gold"]}" stroke-width="2.2" '
        'stroke-linecap="round" stroke-linejoin="round"/>',
        f'<text x="84" y="46" font-size="17" font-weight="650" fill="{t["fg"]}">'
        "Benchmark scorecard</text>",
        f'<text x="84" y="66" font-size="12.5" fill="{t["muted"]}">Public benchmarks, graded by '
        f"each benchmark’s own checker · {escape(data['model'])}</text>",
    ]
    for i, s in enumerate(scores):
        x = TILE_X + i * (TILE_W + TILE_GAP)
        y = TILE_Y
        bar = TILE_W - 36
        out += [
            f'<rect x="{x}" y="{y}" width="{TILE_W}" height="{TILE_H}" rx="10" fill="{t["panel"]}" '
            f'stroke="{t["line"]}"/>',
            f'<text x="{x + 18}" y="{y + 28}" font-size="14" font-weight="650" fill="{t["fg"]}">'
            f"{escape(s['name'])}</text>",
            f'<text x="{x + TILE_W - 18}" y="{y + 28}" font-size="11" text-anchor="end" '
            f'fill="{t["muted"]}">{escape(s["by"])}</text>',
            f'<text x="{x + 18}" y="{y + 76}" font-size="38" font-weight="700" fill="{t["fg"]}" '
            f'letter-spacing="-0.5">{escape(s["value"])}</text>',
            f'<text x="{x + 18 + _value_width(s["value"])}" y="{y + 76}" font-size="13" '
            f'fill="{t["fg2"]}">{escape(s["unit"])}</text>',
            f'<rect x="{x + 18}" y="{y + 90}" width="{bar}" height="6" rx="3" '
            f'fill="{t["track"]}"/>',
            f'<rect x="{x + 18}" y="{y + 90}" width="{round(bar * s["fraction"])}" '
            f'height="6" rx="3" fill="{t["accent"]}"/>',
            f'<text x="{x + 18}" y="{y + 120}" font-size="12" fill="{t["fg2"]}">'
            f"{escape(s['sample'])} · {escape(s['date'])}</text>",
            f'<text x="{x + 18}" y="{y + 139}" font-size="11.5" fill="{t["muted"]}">'
            f"{escape(s['note'])}</text>",
        ]
    out += [
        f'<text x="{TILE_X}" y="{HEIGHT - 26}" font-size="11.5" fill="{t["muted"]}">'
        "Dev tasks, the ones we tune against. The held-out tasks run once, when a version is "
        "frozen. Records: "
        "docs/scores</text>",
        "</svg>",
        "",
    ]
    return "\n".join(out)


def cards() -> dict[Path, str]:
    data = tomllib.loads(SCORES.read_text("utf-8"))
    return {OUT / f"office-{name}.svg": render(data, theme) for name, theme in THEMES.items()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if the SVGs are out of date")
    args = parser.parse_args(argv)
    stale = []
    for path, text in cards().items():
        current = path.read_text("utf-8") if path.exists() else None
        if current == text:
            continue
        if args.check:
            stale.append(path.relative_to(ROOT).as_posix())
        else:
            path.write_text(text, "utf-8", newline="\n")
    if stale:
        print("out of date, run office-agent/scripts/score_card.py: " + ", ".join(stale))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
