"""ListShapes distinguishes SmartArt line breaks from formatting-only run boundaries."""

from pathlib import Path

import pytest

from tests import pptx_fixtures

from .helpers import _tools_by_name

_RUN = "<a:r><a:t>{}</a:t></a:r>"
_FIELD = '<a:fld id="{01234567-89AB-CDEF-0123-456789ABCDEF}" type="custom"><a:t>34</a:t></a:fld>'


@pytest.mark.parametrize(
    ("runs", "expected"),
    [
        (_RUN.format("12") + "<a:br/>" + _RUN.format("34"), "12 34"),
        (_RUN.format("12") + "<a:br/>" + _FIELD, "12 34"),
        (_RUN.format("12") + '<a:r><a:rPr b="1"/><a:t>34</a:t></a:r>', "1234"),
        (_RUN.format("12") + "</a:p><a:p>" + _RUN.format("34"), "12 34"),
    ],
    ids=["soft-break", "soft-break-field", "styled-run", "paragraph"],
)
def test_list_shapes_smartart_breaks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, runs: str, expected: str
) -> None:
    monkeypatch.setattr(
        pptx_fixtures,
        "_NODES",
        (("1", _RUN.format("Plan")), ("2", runs), ("3", _RUN.format("Ship"))),
    )
    deck = tmp_path / "diagram.pptx"
    pptx_fixtures.write_smartart_fixture(deck)
    original = deck.read_bytes()

    result = _tools_by_name(tmp_path)["ListShapes"](path=deck.name, slide=1)

    assert result["shapes"][0]["smartart_text"] == ["Plan", expected, "Ship"]
    assert deck.read_bytes() == original
