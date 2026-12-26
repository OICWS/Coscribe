"""Worksheet features omitted by the writer must not disappear on a cell edit."""

from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from coscribe_xlsx import Scope, compare_fields
from openpyxl import Workbook, load_workbook

from coscribe.tools.office.xlsx import build_spreadsheet_tools

_WATCH = '<cellWatches><cellWatch r="A2"/></cellWatches>'
_IGNORE = '<ignoredErrors><ignoredError sqref="A2" numberStoredAsText="1"/></ignoredErrors>'


def _with_features(data: bytes, features: str) -> bytes:
    output = BytesIO()
    with ZipFile(BytesIO(data)) as original, ZipFile(output, "w") as updated:
        for entry in original.infolist():
            part = original.read(entry)
            if entry.filename == "xl/worksheets/sheet2.xml":
                part = part.replace(b"</worksheet>", features.encode() + b"</worksheet>")
            updated.writestr(entry, part)
    return output.getvalue()


def _example(path: Path, features: str) -> bytes:
    book = Workbook()
    sales = book.active
    assert sales is not None
    sales.title = "Sales"
    sales["B2"] = 3
    book.create_sheet("Archive")["A2"] = "00127"
    book.save(path)
    original = _with_features(path.read_bytes(), features)
    path.write_bytes(original)
    return original


@pytest.mark.parametrize(
    ("features", "labels"),
    [
        (_WATCH, ["watched cells Archive"]),
        (_IGNORE, ["ignored errors Archive"]),
        (_WATCH + _IGNORE, ["ignored errors Archive", "watched cells Archive"]),
    ],
)
@pytest.mark.usefixtures("workbook_rebuild")
def test_write_cells_refuses_before_losing_worksheet_features(
    tmp_path: Path, features: str, labels: list[str]
) -> None:
    path = tmp_path / "source.xlsx"
    original = _example(path, features)
    write = {tool.__name__: tool for tool in build_spreadsheet_tools(tmp_path)}["WriteCells"]
    with pytest.raises(ValueError, match="collateral changes") as raised:
        write(
            path=path.name, blocks=[{"sheet": "Sales", "at": "B2", "rows": [[125]]}], overwrite=True
        )
    for label in labels:
        assert label in str(raised.value)
    assert path.read_bytes() == original
    assert list(tmp_path.glob("*.xlsx")) == [path]


@pytest.mark.parametrize("changed", [False, True])
def test_content_inside_worksheet_features_is_compared(tmp_path: Path, changed: bool) -> None:
    path = tmp_path / "source.xlsx"
    features = _WATCH + _IGNORE
    original = _example(path, features)
    candidate = load_workbook(path)
    candidate["Sales"]["B2"] = 125
    output = BytesIO()
    candidate.save(output)
    if changed:
        features = features.replace('r="A2"', 'r="A3"').replace('sqref="A2"', 'sqref="A3"')
    before, after, gaps = compare_fields(original, _with_features(output.getvalue(), features))
    scope = Scope(before)
    assert scope.request_cell("Sales", "B2", "value")
    report = scope.differences(after)
    assert report.requested == ["cell Sales!B2"]
    assert report.collateral == (
        ["ignored errors Archive", "watched cells Archive"] if changed else []
    )
    assert not gaps and not report.unverified
