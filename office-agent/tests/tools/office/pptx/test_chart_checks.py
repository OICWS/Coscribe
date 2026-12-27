"""Saved native charts with independent bindings, identical titles and matching displays."""

import io
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from coscribe_pptx import check_file, compile_pages
from openpyxl import load_workbook
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

from coscribe.tools import WorkspaceScope, _check_document, build_presentation_tools
from coscribe.tools._check_document import build_check_document_tools

from .helpers import _libreoffice_actually_works

_BOOK = "ppt/embeddings/Microsoft_Excel_Sheet"
_TARGETS = [
    {
        "slide": n,
        "shape": 2,
        "chart": f"ppt/charts/chart{n}.xml",
        "workbook": f"{_BOOK}{n}.xlsx",
        "series": 1,
        "role": "val",
        "formula": "Sheet1!$B$2:$B$3",
        "values": [135, 80],
    }
    for n in (1, 2)
]


def _original(path: Path) -> bytes:
    deck = Presentation()
    for east in (120, 135):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        data = CategoryChartData()
        data.categories = ["East", "West"]
        data.add_series("Revenue", (east, 80))
        chart = slide.shapes.add_chart(XL_CHART_TYPE.LINE, 0, 0, Inches(8), Inches(5), data).chart
        chart.chart_title.text_frame.text = "Same title"
    deck.save(path)
    return path.read_bytes()


def _edit(original: bytes, path: Path, case: str) -> None:
    deck = Presentation(io.BytesIO(original))
    chart = deck.slides[0].shapes[0].chart
    xml = chart._chartSpace
    value = 125 if case == "wrong value" else 135
    if case != "stale cache":
        xml.xpath(".//c:val//c:v")[0].text = str(value)
    workbook = chart.part.chart_workbook
    book = load_workbook(io.BytesIO(workbook.xlsx_part.blob))
    if case != "stale workbook":
        book.active["B2"] = value
    if case in ("uncached formula", "blank"):
        book.active["B2"] = "=100+35" if case == "uncached formula" else None
        cache = xml.xpath(".//c:numCache")[0]
        cache.remove(xml.xpath(".//c:numCache/c:pt")[0])
    if case in ("years", "stale years"):
        book.active["A2"], book.active["A3"] = 2024, 2025
        first, second = xml.xpath(".//c:cat/c:strRef/c:strCache/c:pt/c:v")
        first.text = "2024"
        second.text = "2023" if case == "stale years" else "2025"
    if case == "wrong range":
        book.active["C2"], book.active["C3"] = 135, 80
        xml.xpath(".//c:val//c:f")[0].text = "Sheet1!$C$2:$C$3"
    data = io.BytesIO()
    book.save(data)
    workbook.update_from_xlsx_blob(data.getvalue())
    if case == "wrong workbook":
        other = deck.slides[1].shapes[0].chart
        chart.part.rels["rId1"]._target = other.part.chart_workbook.xlsx_part
    if case in {"title", "invalid title"}:
        chart.value_axis.axis_title.text_frame.text = "Total"
        if case == "invalid title":
            axis = xml.xpath(".//c:valAx")[0]
            axis.append(axis.xpath("./c:title")[0])
    deck.save(path)


@pytest.mark.parametrize(
    ("case", "problem"),
    [
        ("correct", ""),
        ("stale cache", "cache"),
        ("stale workbook", "cache"),
        ("wrong value", "values"),
        ("wrong range", "formula"),
        ("wrong workbook", "workbook"),
        ("title", ""),
        ("invalid title", "dml-chart.xsd"),
    ],
)
def test_saved_chart_controls(tmp_path: Path, case: str, problem: str) -> None:
    source, output = tmp_path / "source.pptx", tmp_path / "out.pptx"
    original = _original(source)
    _edit(original, output, case)
    candidate = output.read_bytes()
    (check,) = build_check_document_tools(tmp_path)
    targets = json.dumps(_TARGETS)
    app = check(path=output.name, expected_charts=targets)
    engine = check_file(output, targets).as_dict()
    assert app["charts"] == engine["charts"]
    first, second = app["charts"]
    assert second["schema"] == "valid" and second["data"] == "consistent"
    assert second["target"] == "matched" and "errors" not in engine["pages"][1]
    assert first["schema"] == ("invalid" if case == "invalid title" else "valid")
    assert first["data"] == ("mismatch" if case.startswith("stale") else "consistent")
    assert engine["ok"] is (not problem)
    if problem:
        assert any(problem in error for error in engine["pages"][0]["errors"])
        assert any(f["where"] == {"slide": 1} and problem in f["problem"] for f in app["findings"])
    else:
        assert app["findings"] == [] and first["target"] == "matched"
    assert output.read_bytes() == candidate and source.read_bytes() == original


@pytest.mark.parametrize("sheet", ["Sheet1", "SHEET1", "sHeEt1", "Other"])
@pytest.mark.parametrize("stale", [False, True])
def test_a_sheet_is_found_whatever_the_case_of_its_name(
    tmp_path: Path, sheet: str, stale: bool
) -> None:
    path = tmp_path / "deck.pptx"
    deck = Presentation(io.BytesIO(_original(path)))
    xml = deck.slides[0].shapes[0].chart._chartSpace
    for formula in xml.xpath(".//c:f"):
        formula.text = formula.text.replace("Sheet1", sheet)
    if stale:
        xml.xpath(".//c:val//c:v")[0].text = "701"
    deck.save(path)

    first = check_file(path).as_dict()["charts"][0]

    found = "mismatch" if stale else "consistent"
    assert first["data"] == ("unchecked" if sheet == "Other" else found)
    assert all(r["formula"].startswith(sheet) for r in first.get("ranges", []))


def test_without_expectations_reports_only_what_the_deck_can_prove(tmp_path: Path) -> None:
    source, output = tmp_path / "source.pptx", tmp_path / "out.pptx"
    _edit(_original(source), output, "wrong value")
    (check,) = build_check_document_tools(tmp_path)
    first, second = check(path=output.name)["charts"]
    assert first["target"] == "not supplied" and first["data"] == "consistent"
    assert first["workbook"] != second["workbook"]
    _edit(source.read_bytes(), output, "stale cache")
    assert "cache" in check(path=output.name)["findings"][0]["problem"]


@pytest.mark.real_libreoffice
@pytest.mark.skipif(not _libreoffice_actually_works(), reason="LibreOffice required")
def test_a_successful_preview_does_not_clear_a_schema_failure(tmp_path: Path) -> None:
    path = tmp_path / "out.pptx"
    _edit(_original(tmp_path / "input.pptx"), path, "invalid title")
    tools = {
        t.__name__: t for t in build_presentation_tools(tmp_path, state_dir=tmp_path / "state")
    }
    preview = tools["PreviewSlides"](path=path.name)
    assert len(preview["preview_paths"]) == 2
    (check,) = build_check_document_tools(tmp_path)
    assert check(path=path.name)["charts"][0]["schema"] == "invalid"


def test_unreadable_workbook_does_not_hide_other_findings(tmp_path: Path) -> None:
    path = tmp_path / "out.pptx"
    deck = Presentation(io.BytesIO(_original(tmp_path / "original.pptx")))
    chart = deck.slides[0].shapes[0].chart
    chart.part.chart_workbook.update_from_xlsx_blob(b"not a workbook")
    deck.save(path)
    (check,) = build_check_document_tools(tmp_path)
    report = check(path=path.name)
    first, second = report["charts"]
    assert first["schema"] == "valid" and first["data"] == "unchecked"
    assert report["not_checked"] and second["data"] == "consistent"
    assert not check_file(path).ok


def test_reordered_points_and_missing_shape(tmp_path: Path) -> None:
    path = tmp_path / "out.pptx"
    deck = Presentation(io.BytesIO(_original(tmp_path / "original.pptx")))
    chart = deck.slides[0].shapes[0].chart
    cache = chart._chartSpace.xpath(".//c:numCache")[0]
    cache.append(chart._chartSpace.xpath(".//c:numCache/c:pt")[0])
    deck.save(path)
    report = check_file(path, json.dumps([_TARGETS[0] | {"shape": 3}]))
    assert report.charts[0]["data"] == "consistent"
    assert report.charts[0]["ranges"][-1] == {
        "series": 1,
        "role": "val",
        "formula": "Sheet1!$B$2:$B$3",
    }
    assert not report.ok and "missing" in report.pages[0].errors[0]


def test_dangling_slide_link_is_reported_at_the_right_slide(tmp_path: Path) -> None:
    path = tmp_path / "out.pptx"
    deck = Presentation(io.BytesIO(_original(tmp_path / "original.pptx")))
    node = deck.slides[1]._element.xpath(".//c:chart")[0]
    node.set("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", "rId99")
    deck.save(path)
    report = check_file(path)
    assert not report.ok and report.charts[1]["schema"] == "unchecked"
    assert not report.pages[0].errors and report.pages[1].errors


async def _reports(
    path: Path, monkeypatch: pytest.MonkeyPatch, targets: str = ""
) -> tuple[dict, dict]:
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[4] / "packages/coscribe-mcp/src")
    )
    from coscribe_mcp.server import create_server
    from mcp.shared.memory import create_connected_server_and_client_session

    (check,) = build_check_document_tools(path.parent)
    args = {"path": path.name, "expected_charts": targets}
    app = check(**args)
    async with create_connected_server_and_client_session(create_server(path.parent)) as session:
        response = await session.call_tool("check_deck", args)
    mcp = response.structuredContent
    assert not response.isError and mcp and mcp.get("charts") == app.get("charts")
    return app, mcp


@pytest.mark.parametrize("case", ["uncached formula", "blank"])
async def test_omitted_point_requires_a_real_blank(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    path = tmp_path / "out.pptx"
    _edit(_original(tmp_path / "input.pptx"), path, case)
    targets = json.dumps([_TARGETS[0] | {"values": [None, 80]}])
    app, mcp = await _reports(path, monkeypatch, targets)
    first, second = mcp["charts"]
    assert second["data"] == "consistent"
    if case == "blank":
        assert mcp["ok"] and first["data"] == "consistent" and first["target"] == "matched"
    else:
        assert first["data"] == "unchecked" and first["target"] == "failed" and not mcp["ok"]
        assert "slide 1 chart shape 2" in app["not_checked"]
        assert any("formula" in w and "B2" in w for w in mcp["pages"][0]["warnings"])


@pytest.mark.parametrize("case", ["years", "stale years"])
async def test_string_categories_from_numeric_years(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    path = tmp_path / "out.pptx"
    _edit(_original(tmp_path / "input.pptx"), path, case)
    category = {"role": "cat", "formula": "Sheet1!$A$2:$A$3", "values": ["2024", "2025"]}
    app, mcp = await _reports(path, monkeypatch, json.dumps([_TARGETS[0] | category]))
    first = app["charts"][0]
    if case == "years":
        assert mcp["ok"] and first["data"] == "consistent" and first["target"] == "matched"
    else:
        assert not mcp["ok"] and first["data"] == "mismatch" and first["target"] == "failed"
        assert any("cache 2023 differs from workbook 2025" in f["problem"] for f in app["findings"])


def _waterfall(path: Path) -> None:
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">
    <g id="revenue" data-pptx-replace-with="chart"><metadata type="application/json">
    {"x":64, "y":160, "width":560, "height":480, "type":"waterfall",
     "categories":["East","West"], "values":[135,80]}
    </metadata></g></svg>"""
    assert compile_pages([("p1", svg)], path).ok


async def test_native_waterfall_is_explicitly_unchecked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "waterfall.pptx"
    _waterfall(path)
    app, mcp = await _reports(path, monkeypatch)
    assert "slide 1 chart shape 2" in app["not_checked"]
    (chart,) = mcp["charts"]
    assert chart["chart"] == "ppt/charts/chartEx1.xml"
    assert not mcp["ok"] and chart["schema"] == chart["data"] == "unchecked"
    assert any("ChartEx" in w for w in mcp["pages"][0]["warnings"])


def _column(path: Path, *, stale: bool, uncached: bool, waterfall: bool) -> None:
    deck = Presentation(path) if waterfall else Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    data = CategoryChartData()
    data.categories = ["East", "West"]
    data.add_series("Revenue", (135, 80))
    chart = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, Inches(8), Inches(5), data
    ).chart
    xml = chart._chartSpace
    # python-pptx emits signed axis IDs for column charts. Keep the fixture schema valid.
    for axis in xml.xpath(".//c:axId | .//c:crossAx"):
        axis.set("val", axis.get("val").lstrip("-"))
    if stale:
        xml.xpath(".//c:cat//c:pt[@idx='0']/c:v")[0].text = "Stale Category"
    if uncached:
        workbook = chart.part.chart_workbook
        book = load_workbook(io.BytesIO(workbook.xlsx_part.blob))
        book.active["B2"] = "=200-65"
        stream = io.BytesIO()
        book.save(stream)
        workbook.update_from_xlsx_blob(stream.getvalue())
        cache = xml.xpath(".//c:val//c:numCache")[0]
        cache.remove(xml.xpath(".//c:val//c:numCache/c:pt[@idx='0']")[0])
    deck.save(path)


@pytest.mark.parametrize(
    ("case", "data", "calls"),
    [
        ("mismatch-uncached", "mismatch", 2),
        ("clean", "consistent", 1),
        ("mismatch", "mismatch", 1),
        ("uncached", "unchecked", 2),
        ("chartex", "unchecked", 2),
        ("chartex-mismatch", "mismatch", 2),
    ],
)
def test_check_document_reuses_only_complete_chart_checks(
    tmp_path: Path, case: str, data: str, calls: int
) -> None:
    path = tmp_path / f"chart-{case}.pptx"
    waterfall = "chartex" in case
    if waterfall:
        _waterfall(path)
    if case != "chartex":
        _column(path, stale="mismatch" in case, uncached="uncached" in case, waterfall=waterfall)
    (check,) = build_check_document_tools(tmp_path)
    with (
        WorkspaceScope.track_extra_folders([]),
        patch.object(_check_document, "check_file", wraps=_check_document.check_file) as engine,
    ):
        first = check(path=path.name)
        second = check(path=path.name)
    for receipt in (first, second):
        chart = receipt["charts"][-1]
        assert chart["data"] == data
        if case != "chartex":
            assert chart["schema"] == "valid"
        findings = receipt["findings"]
        if data == "mismatch":
            assert any(
                f["severity"] == "error"
                and "Stale Category differs from workbook East" in f["problem"]
                for f in findings
            )
        if "uncached" in case:
            assert any(
                f["severity"] == "warning" and "formula in B2 has no cached value" in f["problem"]
                for f in findings
            )
        if waterfall:
            assert any("ChartEx" in f["problem"] for f in findings)
    expected = {"slide 1 chart shape 2"} if calls == 2 else set()
    assert (set(first["not_checked"]), "reuse_note" in second, engine.call_count) == (
        expected,
        calls == 1,
        calls,
    )
    assert second["not_checked"] == first["not_checked"]
