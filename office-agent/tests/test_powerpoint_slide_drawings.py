"""An Office save can rewrite every drawing even if only one title changed."""

from __future__ import annotations

import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from coscribe_pptx.manifest import MANIFEST, package_digest
from lxml import etree as ET

from coscribe.tools.office.pptx import DeckChangedError, read_deck
from coscribe.tools.office.pptx.engine import build_deck
from coscribe.tools.office.pptx.engine.build import matches_build

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_deck_engine import CARDS

# Shortened versions of the Q3 model recording used for the Windows experiment.
_START = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"
 font-family="Microsoft YaHei, Arial">
 <rect x="0" y="0" width="1280" height="720" fill="#FFFFFF"/>
 <text id="title" x="64" y="118" font-size="40" fill="#1E293B">Q3 经营分析</text>
"""
_CHART = (
    _START
    + """<g id="month-chart" data-pptx-replace-with="chart">
 <metadata type="application/json">
 {"x":64,"y":190,"width":620,"height":400,"type":"column",
 "categories":["7 月","8 月","9 月"],
 "series":[{"name":"销售额（万元）","values":[547.7,476.1,533.3]}]}
 </metadata></g><desc id="notes">三个月看走势</desc></svg>"""
)
_TABLE = (
    _START
    + """<g id="matrix-table" data-pptx-replace-with="table">
 <metadata type="application/json">
 {"x":64,"y":196,"width":660,"height":296,"schema":"ppt-master.semantic-table.v2",
 "columns":["区域","扫地机器人","智能音箱"],"rows":[["华东","93.8","37.4"],["华中","80.5","47.1"]]}
 </metadata></g></svg>"""
)
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_A16 = "{http://schemas.microsoft.com/office/drawing/2014/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"


def _office_save(deck: Path, edit: str) -> None:
    with ZipFile(deck) as z:
        parts = {name: z.read(name) for name in z.namelist()}
    for n in (1, 2, 3):
        part = f"ppt/slides/slide{n}.xml"
        root = ET.fromstring(parts[part])
        top = root.find(f"{_P}cSld/{_P}spTree/{_P}grpSpPr")
        frame = ET.SubElement(top, _A + "xfrm")
        for tag in ("off", "ext", "chOff", "chExt"):
            axes = ("x", "y") if tag.endswith(("off", "Off")) else ("cx", "cy")
            ET.SubElement(frame, _A + tag, {a: "0" for a in axes})
        if n == 1:
            rels = "ppt/slides/_rels/slide1.xml.rels"
            links = ET.fromstring(parts[rels])
            chart = next(r for r in links if r.get("Type").endswith("/chart"))
            notes = next(r for r in links if r.get("Type").endswith("/notesSlide"))
            chart.attrib["Id"], notes.attrib["Id"] = notes.get("Id"), chart.get("Id")
            if edit != "repoint":
                root.find(".//{*}chart").set(_R + "id", chart.get("Id"))
            parts[rels] = ET.tostring(links)
        elif n == 2:
            if edit == "title":
                root.find(".//{*}t").text = "POWERPOINT 2083"
            elif edit == "glow":
                props = root.find(".//{*}spPr")
                effects = ET.SubElement(props, _A + "effectLst")
                glow = ET.SubElement(effects, _A + "glow", rad="114300")
                ET.SubElement(glow, _A + "srgbClr", val="80C0FF")
            elif edit == "move":
                frame[0].set("x", "1")
            elif edit == "group":
                root.find(f".//{_P}grpSp/{_P}grpSpPr/{_A}xfrm/{_A}chOff").set("x", "0")
        else:
            for tag, field, start, uri in (
                ("gridCol", "colId", 20000, "{9D8B030D-6E8A-4147-A177-3AD203B41FA5}"),
                ("tr", "rowId", 10000, "{0D108BD9-81ED-4DB2-BD59-A6C34878D82A}"),
            ):
                for i, row in enumerate(root.iter(_A + tag)):
                    ext = ET.SubElement(ET.SubElement(row, _A + "extLst"), _A + "ext", uri=uri)
                    ET.SubElement(ext, _A16 + field, val=str(start + i))
                    if edit == "extension":
                        ext.set("custom", "yes")
            for p in list(root.iterfind(f".//{_A}tbl//{_A}pPr")):
                if not p.attrib and not len(p):
                    p.getparent().remove(p)
            if edit == "cell":
                root.find(f".//{_A}tbl//{_A}t").text = "新区域"
        parts[part] = ET.tostring(root)
    with ZipFile(deck, "w") as out:
        for name, data in parts.items():
            out.writestr(name, data)


@pytest.mark.parametrize(
    ("edit", "number"),
    [
        ("", 0),
        ("repoint", 1),
        ("title", 2),
        ("glow", 2),
        ("move", 2),
        ("group", 2),
        ("cell", 3),
        ("extension", 3),
    ],
)
def test_only_observed_rewrites_match_and_the_package_stays_protected(
    tmp_path: Path, edit: str, number: int
) -> None:
    deck = _deck(tmp_path, ("01.svg", _CHART), ("02.svg", CARDS), ("03.svg", _TABLE))
    folder = tmp_path / "pages"
    original = package_digest(deck)
    _office_save(deck, edit)
    before = _snapshot(tmp_path)
    opened = read_deck(deck)
    assert original != package_digest(deck)
    assert opened["changed"] and not matches_build(deck, folder)
    assert [s["drawingMatchesPage"] for s in opened["slides"]] == [n != number for n in (1, 2, 3)]
    with pytest.raises(DeckChangedError):
        build_deck(folder, deck, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before


def test_an_unrecorded_drawing_or_changed_source_is_never_assumed_current(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _CHART), ("02.svg", CARDS), ("03.svg", _TABLE))
    folder = tmp_path / "pages"
    record = folder / MANIFEST
    manifest = json.loads(record.read_bytes())
    manifest["pages"][0].pop("drawing", None)
    record.write_text(json.dumps(manifest), encoding="utf-8")
    (folder / "02.svg").write_text(CARDS + "\n", encoding="utf-8")
    _office_save(deck, "")
    result = read_deck(deck)
    assert [s["drawingMatchesPage"] for s in result["slides"]] == [False, False, True]


def test_relative_property_namespace_on_an_office_extension_remains_readable(
    tmp_path: Path,
) -> None:
    deck = _deck(tmp_path, ("01.svg", _CHART))
    with ZipFile(deck) as z:
        parts = {name: z.read(name) for name in z.namelist()}
    page = "ppt/slides/slide1.xml"
    parts[page] = parts[page].replace(
        b"</p:sld>",
        b'<p:extLst><p:ext uri="vendor"><x:item xmlns:x="properties"/></p:ext></p:extLst></p:sld>',
    )
    with ZipFile(deck, "w") as z:
        for name, value in parts.items():
            z.writestr(name, value)
    opened = read_deck(deck)
    assert opened["changed"] and not opened["slides"][0]["drawingMatchesPage"]


@pytest.mark.parametrize("axis", ["cx", "cy"])
def test_changing_only_the_canvas_changes_every_drawing(tmp_path: Path, axis: str) -> None:
    """An unchanged drawing on a different canvas is not a safe page preview."""
    deck = _deck(tmp_path, ("01.svg", _CHART), ("02.svg", CARDS), ("03.svg", _TABLE))
    with ZipFile(deck) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    root = ET.fromstring(parts["ppt/presentation.xml"])
    size = root.find(_P + "sldSz")
    size.set(axis, str(int(size.get(axis)) + 1))
    parts["ppt/presentation.xml"] = ET.tostring(root)
    with ZipFile(deck, "w") as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    original = _snapshot(tmp_path)
    view = read_deck(deck)
    assert view["changed"]
    assert not any(s["drawingMatchesPage"] for s in view["slides"])
    assert _snapshot(tmp_path) == original
