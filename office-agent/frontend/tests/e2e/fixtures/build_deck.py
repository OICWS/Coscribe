"""Builds a deck from two slide pages in a workspace, for the Slides panel spec:
`python build_deck.py <workspace> <name>` writes `<name>.pptx` and its pages folder."""

import shutil
import sys
from pathlib import Path

from coscribe.tools.office.pptx.engine import build_deck
from tests.test_deck_engine import CARDS, COVER

workspace, name = Path(sys.argv[1]), sys.argv[2]
folder = workspace / f"{name}-pages"
shutil.rmtree(folder, ignore_errors=True)
folder.mkdir(parents=True)
if sys.argv[3:] == ["4:3"]:
    (folder / "01-cover.svg").write_text(
        """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 720">
        <rect x="0" y="0" width="960" height="720" fill="#122a43"/>
        <rect x="72" y="76" width="88" height="8" fill="#5eeaca"/>
        <text x="72" y="164" font-size="26" fill="#5eeaca">FIELD NOTES   /   2026</text>
        <text x="72" y="282" font-size="62" fill="#ffffff">Coastal <tspan
        font-weight="bold">survey</tspan></text>
        <text x="72" y="352" font-size="32" fill="#c4ddf0">North Atlantic</text>
        <circle cx="768" cy="564" r="100" fill="#3474a4"/>
        <circle cx="820" cy="564" r="60" fill="#5eeaca"/>
        </svg>""",
        encoding="utf-8",
    )
else:
    (folder / "01-cover.svg").write_text(COVER, encoding="utf-8")
    # Place the title near the top to exercise the toolbar's below-selection layout.
    (folder / "02-cards.svg").write_text(
        CARDS.replace('x="64" y="90"', 'x="64" y="43"'), encoding="utf-8"
    )
report = build_deck(folder, workspace / f"{name}.pptx", resource_root=workspace)
if not report.ok:
    sys.exit(f"the deck did not build: {report}")
