"""Protect chart positions and their data bindings through an unrelated WriteCells edit."""

from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from lxml import etree
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.drawing.spreadsheet_drawing import (
    AbsoluteAnchor,
    AnchorMarker,
    OneCellAnchor,
    TwoCellAnchor,
)
from openpyxl.drawing.xdr import XDRPoint2D, XDRPositiveSize2D

from coscribe.tools.office.xlsx import build_spreadsheet_tools
from coscribe.tools.office.xlsx.original import Original

_SAMPLES = ("absolute-two.xlsx", "one-cell-offset-two.xlsx")


def _sample(path: Path, count: int = 2) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "Inputs"
    sheet.append(["Label", "Edit me", "Data 1", "Data 2"])
    sheet.append(["row 1", 3, 4, 5])
    sheet.append(["row 2", 8, 10, 12])
    for i in range(count):
        chart = BarChart()
        chart.title = f"Protected native chart {i + 1}"
        chart.add_data(Reference(sheet, min_col=3 + i, min_row=1, max_row=3), titles_from_data=True)
        chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=3))
        size = XDRPositiveSize2D(1828800, 914400)
        off = (1143, 4953)[i]
        start = AnchorMarker(col=4, row=5, colOff=off, rowOff=off)
        if path.name == _SAMPLES[0]:
            anchor = AbsoluteAnchor(pos=XDRPoint2D((114300, 2214300)[i], 215900), ext=size)
        elif path.name == _SAMPLES[1]:
            anchor = OneCellAnchor(_from=start, ext=size)
        else:
            anchor = TwoCellAnchor(_from=start, to=AnchorMarker(col=9, row=12, rowOff=50))
        sheet.add_chart(chart, anchor)
    book.save(path)


def _bindings(path: Path) -> dict[str, Any]:
    result = {}
    for chart in load_workbook(path)["Inputs"]._charts:
        anchor = chart.anchor
        origin = anchor.pos if isinstance(anchor, AbsoluteAnchor) else anchor._from
        (series,) = chart.series
        title = chart.title.tx.rich.p[0].r[0].t
        result[title] = (
            type(anchor),
            origin,
            anchor.ext,
            series.tx.strRef.f,
            series.val.numRef.f,
            (series.cat.strRef or series.cat.numRef).f,
        )
    return result


def _write(path: Path) -> dict[str, Any]:
    tools = {t.__name__: t for t in build_spreadsheet_tools(path.parent)}
    return tools["WriteCells"](
        path=path.name, blocks=[{"sheet": "Inputs", "at": "B2", "rows": [[125]]}], overwrite=True
    )["receipt"]


@pytest.mark.parametrize("name", _SAMPLES)
def test_write_preserves_each_native_chart(tmp_path: Path, name: str) -> None:
    source = tmp_path / name
    _sample(source)
    original = source.read_bytes()
    path = tmp_path / "edited.xlsx"
    path.write_bytes(original)
    before = _bindings(source)
    assert len(before) == 2 and load_workbook(path)["Inputs"]["B2"].value == 3
    receipt = _write(path)
    assert receipt["requested"] == ["cell Inputs!B2"] and not receipt["collateral"]
    assert load_workbook(path)["Inputs"]["B2"].value == 125
    assert _bindings(path) == before
    assert source.read_bytes() == original


def _patch_stage(monkeypatch: pytest.MonkeyPatch, change: str) -> None:
    from coscribe.tools.office.xlsx import build

    save = build._save

    def staged(book: Any, target: Path) -> Path:
        stage = save(book, target)
        with ZipFile(stage) as archive:
            parts = {name: archive.read(name) for name in archive.namelist()}
        drawing = "xl/drawings/drawing1.xml"
        rels = "xl/drawings/_rels/drawing1.xml.rels"
        root = etree.fromstring(parts[drawing])
        links = etree.fromstring(parts[rels])
        if change in ("swap", "renumber"):
            first, second = links
            a, b = first.get("Target"), second.get("Target")
            first.set("Target", b)
            second.set("Target", a)
            if change == "renumber":
                x, y = a.lstrip("/"), b.lstrip("/")
                parts[x], parts[y] = parts[y], parts[x]
                for node in root.findall(".//{*}chart") + list(links):
                    key = next(k for k in node.attrib if k.endswith("}id") or k == "Id")
                    node.set(key, node.get(key) + "0")
                root.insert(0, root[1])
        elif change == "absolute":
            pos = root[0].find("{*}pos")
            pos.set("x", str(int(pos.get("x")) + 190500))
        elif change == "size":
            root[0].find("{*}ext").set("cx", "1828801")
        else:
            marker = root[0].find(change)
            marker.text = str(int(marker.text) + (19050 if change.endswith("colOff") else 1))
        parts[drawing] = etree.tostring(root)
        parts[rels] = etree.tostring(links)
        with ZipFile(stage, "w") as archive:
            for name, data in parts.items():
                archive.writestr(name, data)
        return stage

    monkeypatch.setattr(build, "_save", staged)


@pytest.mark.parametrize(
    ("name", "change"),
    [
        (_SAMPLES[0], "absolute"),
        (_SAMPLES[1], "{*}from/{*}colOff"),
        (_SAMPLES[1], "size"),
        ("two-cell.xlsx", "{*}to/{*}rowOff"),
    ],
)
@pytest.mark.usefixtures("workbook_rebuild")
def test_small_chart_move_stops_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, change: str
) -> None:
    path = tmp_path / name
    _sample(path, count=1)
    original = path.read_bytes()
    with monkeypatch.context() as patch:
        _patch_stage(patch, change)
        with pytest.raises(ValueError, match="collateral.*chart Inputs!"):
            _write(path)
    assert path.read_bytes() == original
    assert _write(path)["requested"] == ["cell Inputs!B2"]


@pytest.mark.parametrize("name", _SAMPLES)
@pytest.mark.usefixtures("workbook_rebuild")
def test_chart_parts_may_be_renumbered_but_not_rebound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    path = tmp_path / name
    _sample(path)
    original = path.read_bytes()
    with monkeypatch.context() as patch:
        _patch_stage(patch, "swap")
        # It would find each chart by its place and undo the swap.
        patch.setattr(Original, "charts", lambda *_: None)
        with pytest.raises(ValueError, match="collateral.*series Inputs!"):
            _write(path)
    assert path.read_bytes() == original
    before = _bindings(path)
    _patch_stage(monkeypatch, "renumber")
    assert _write(path)["requested"] == ["cell Inputs!B2"]
    assert load_workbook(path)["Inputs"]["B2"].value == 125
    assert _bindings(path) == before


@pytest.mark.parametrize("identical", [False, True])
def test_chart_edit_must_identify_one_chart(tmp_path: Path, identical: bool) -> None:
    path = tmp_path / _SAMPLES[1]
    _sample(path)
    if identical:
        book = load_workbook(path)
        first, second = book["Inputs"]._charts
        second.anchor._from = first.anchor._from
        book.save(path)
    original = path.read_bytes()
    tools = {t.__name__: t for t in build_spreadsheet_tools(tmp_path)}
    with pytest.raises(ValueError, match="Several charts at Inputs!E6"):
        tools["EditSpreadsheet"](
            path=path.name, ops=[{"op": "delete_chart", "sheet": "Inputs", "at": "E6"}]
        )
    assert path.read_bytes() == original


def test_ambiguous_placement_does_not_report_ranked_charts_as_deleted(tmp_path: Path) -> None:
    from coscribe_xlsx import Scope, compare_fields

    path = tmp_path / _SAMPLES[1]
    _sample(path)
    original = path.read_bytes()
    book = load_workbook(path)
    sheet = book["Inputs"]
    first, second = sheet._charts
    second.anchor._from = first.anchor._from
    sheet["B2"] = 125
    book.save(path)

    before, after, gaps = compare_fields(original, path.read_bytes())
    assert gaps == {("Inputs", "chart", "E6"): "ambiguous_chart"}
    assert Scope(before).differences(after).collateral == ["cell Inputs!B2"]
