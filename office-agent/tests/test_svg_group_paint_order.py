"""First save of a generated slide must not bring an unrelated label above an overlay."""

from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from coscribe.tools.office.pptx.engine import build_deck, local_edit
from coscribe.tools.office.pptx.engine.view_edit import save_slide, slide_parts
from coscribe.tools.office.pptx.engine.view_history import step_history

from .test_svg_to_section import _A, _P, _shapes, _slides, _texts

LABEL = '<text id="label" x="344" y="350" font-size="32">LABEL</text>'
PATCH = '<rect id="patch" x="300" y="260" width="300" height="130" fill="#FFA000"/>'
PATH = '<path id="patch" d="M300 260h300v130h-300Z" fill="#FFA000"/>'
BACK = '<path id="back" d="M280 240h340v170h-340Z" fill="#00AA55"/>'
CIRCLE = '<circle cx="800" cy="500" r="20" fill="#112233"/>'


def _order(deck: Path) -> list[str]:
    paints = []
    for shape in _slides(deck)[0].iter(f"{_P}sp"):
        text = "".join(t.text or "" for t in shape.iter(f"{_A}t"))
        fill = shape.find(f"{_P}spPr/{_A}solidFill/{_A}srgbClr")
        if text or fill is not None:
            paints.append(text or fill.attrib["val"])
    return paints


@pytest.mark.parametrize(
    ("group", "expected", "editable"),
    [
        (LABEL + PATCH, ["LABEL", "FFA000"], True),
        (PATCH + LABEL, ["FFA000", "LABEL"], True),
        (LABEL + CIRCLE, ["LABEL", "112233"], True),
        (LABEL + PATH, ["LABEL", "FFA000"], True),
        (PATH + LABEL, ["FFA000", "LABEL"], True),
        (LABEL + PATH.replace("300 260", "300 460"), ["LABEL", "FFA000"], True),
        ('<g transform="translate(6 4)">' + LABEL + PATCH + "</g>", ["LABEL", "FFA000"], True),
        (
            '<g transform="translate(6 4)">' + CIRCLE + LABEL + PATCH + "</g>",
            ["112233", "LABEL", "FFA000"],
            True,
        ),
        # Between two drawings: the group stays one drawing where the later one covers the text.
        (BACK + LABEL + PATH, ["00AA55", "LABEL", "FFA000"], False),
        (
            '<g transform="translate(6 4)">' + BACK + LABEL + "</g>" + PATH,
            ["00AA55", "LABEL", "FFA000"],
            False,
        ),
        (BACK + LABEL + PATH.replace("300 260", "300 460"), ["00AA55", "FFA000", "LABEL"], True),
    ],
)
@pytest.mark.parametrize("converts", [True, False])
def test_editing_unrelated_title_preserves_group_order(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    group: str,
    expected: list[str],
    editable: bool,
    converts: bool,
) -> None:
    if converts:
        # Exercise the section fallback independently of the local edit writers.
        monkeypatch.setattr(local_edit, "plan", lambda *args, removed=None: None)
    pages = tmp_path / "pages"
    pages.mkdir()
    original = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">'
        '<text id="title" x="40" y="70" font-size="36">A title</text>'
        f'<g id="card">{group}</g></svg>'
    )
    (pages / "01.svg").write_text(original)
    deck = tmp_path / "presentation.pptx"
    assert build_deck(pages, deck).ok
    # The page itself always has the authored order, also where the first save moves a free text.
    apart = ["00AA55", "LABEL", "FFA000"] if BACK in group else expected
    # The card moves a text that stands free between two drawings, so that page is converted.
    converts = converts or (BACK in group and editable)
    if not converts:
        expected = apart
    assert _order(deck) == ["A title", *apart]
    before_shapes, before_text = _shapes(deck), _texts(deck)[0]
    panel = slide_parts(deck, 0, tmp_path, bind_objects=True, include_selection=True)
    parsed = ET.fromstring(panel["source"])
    assert (parsed.find("p[@id='label']") is not None) == editable
    saved = save_slide(
        deck,
        0,
        source=panel["source"].replace("A title", "B title"),
        version=panel["version"],
        resource_root=tmp_path,
        removed_ids=[],
    )
    assert not saved["problems"]
    assert slide_parts(deck, 0, tmp_path, bind_objects=True)["name"] == (
        "01.html" if converts else "01.svg"
    )
    assert _order(deck) == ["B title", *expected]
    assert _shapes(deck) == before_shapes
    assert _texts(deck)[0] == [(t.replace("A title", "B title"), *p) for t, *p in before_text]
    step_history(deck, -1, resource_root=tmp_path)
    assert (pages / "01.svg").read_text() == original
    assert _order(deck) == ["A title", *apart]
    step_history(deck, 1, resource_root=tmp_path)
    assert _order(deck) == ["B title", *expected]
