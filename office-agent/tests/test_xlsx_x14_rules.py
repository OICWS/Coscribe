"""Check the extension Excel uses for the negative half of a data bar."""

from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from coscribe_xlsx import Scope, compare_fields, snapshot
from openpyxl import Workbook

_PART = "xl/worksheets/sheet1.xml"
_ID = b"{DA7ABA51-AAAA-BBBB-0001-000000000001}"
_BASE = b"""<conditionalFormatting sqref="A1:A2">
 <cfRule type="dataBar" priority="1"><dataBar><cfvo type="min"/><cfvo type="max"/>
 <color rgb="FF0000FF"/></dataBar>
 <extLst><ext xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
 uri="{B025F937-C7B1-47D3-B67F-A62EFF666E3E}"><x14:id>GUID</x14:id></ext></extLst></cfRule></conditionalFormatting>"""
_EXTENSION = b"""<extLst><ext xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
 uri="{78C0D931-6437-407d-A8EE-F0AAD7539E65}"><x14:conditionalFormattings>
 <x14:conditionalFormatting xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main">
 <x14:cfRule type="dataBar" id="GUID"><x14:dataBar negativeBarColorSameAsPositive="0">
 <x14:cfvo type="autoMin"/><x14:cfvo type="autoMax"/>
 <x14:negativeFillColor rgb="FFFF0000"/></x14:dataBar></x14:cfRule>
 <xm:sqref>A1:A2</xm:sqref></x14:conditionalFormatting>
 </x14:conditionalFormattings></ext></extLst>"""
_CELL = (b"<v>3</v>", b"<v>125</v>")
_MODERN = (b"FFFF0000", b"FF00FF00")
_LEGACY = (b"FF0000FF", b"FF00FF00")
_RULE = ("Sales", "rule", "A1:A2 #1")


def _change(data: bytes, *edits: tuple[bytes, bytes]) -> bytes:
    if not edits:
        return data
    out = BytesIO()
    with ZipFile(BytesIO(data)) as source, ZipFile(out, "w") as target:
        for entry in source.infolist():
            content = source.read(entry)
            if entry.filename == _PART:
                for old, new in edits:
                    assert content.count(old) == 1
                    content = content.replace(old, new)
            target.writestr(entry, content)
    return out.getvalue()


@pytest.fixture
def bars() -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Sales"
    sheet.append([-5])
    sheet.append([5, 3])
    out = BytesIO()
    book.save(out)
    return _change(
        out.getvalue(),
        (b"</sheetData>", b"</sheetData>" + _BASE.replace(b"GUID", _ID)),
        (b"</worksheet>", _EXTENSION.replace(b"GUID", _ID) + b"</worksheet>"),
    )


@pytest.mark.parametrize("edits", [(), (_CELL,), (_MODERN,), (_LEGACY,), (_CELL, _MODERN)])
def test_data_bar_preservation(bars: bytes, edits: tuple[tuple[bytes, bytes], ...]) -> None:
    candidate = _change(bars, *edits)
    before, after, gaps = compare_fields(bars, candidate)
    scope = Scope(before)
    if _CELL in edits:
        assert scope.request_cell("Sales", "B2", "value")
    report = scope.differences(after)
    assert report.requested == (["cell Sales!B2"] if _CELL in edits else [])
    changed = _MODERN in edits or _LEGACY in edits
    assert report.collateral == (["rule Sales!A1:A2 #1"] if changed else [])
    assert not gaps and not report.unverified and not report.allowed_consequences


def test_extension_belongs_to_second_rule_after_a_legacy_rule(bars: bytes) -> None:
    first = b'<cfRule type="expression" priority="2"><formula>A1&gt;0</formula></cfRule>'
    start = b'<conditionalFormatting sqref="A1:A2">'
    data = _change(bars, (start, start + first))
    before, after, gaps = compare_fields(data, _change(data, _MODERN))
    assert not gaps
    assert Scope(before).differences(after).collateral == ["rule Sales!A1:A2 #2"]


def test_xml_prefix_does_not_change_the_rule(bars: bytes) -> None:
    out = BytesIO()
    with ZipFile(BytesIO(bars)) as source, ZipFile(out, "w") as target:
        for entry in source.infolist():
            content = source.read(entry)
            if entry.filename == _PART:
                content = content.replace(b"x14", b"modern")
            target.writestr(entry, content)
    assert snapshot(bars) == snapshot(out.getvalue())


def test_duplicate_extension_id_cannot_choose_a_color(bars: bytes) -> None:
    start = b'<x14:cfRule type="dataBar"'
    bars_xml = _EXTENSION.replace(b"GUID", _ID)
    rule = bars_xml[
        bars_xml.index(start) : bars_xml.index(b"</x14:cfRule>") + len(b"</x14:cfRule>")
    ]
    duplicate = _change(bars, (rule, rule + rule.replace(*_MODERN)))
    assert compare_fields(bars, duplicate)[2] == {_RULE: "ambiguous_x14_rule"}


def test_unlinked_extension_is_not_silently_ignored(bars: bytes) -> None:
    orphan = _change(bars, (b'id="' + _ID + b'"', b'id="{00000000-AAAA-BBBB-0001-000000000001}"'))
    gaps = compare_fields(bars, orphan)[2]
    assert _RULE in gaps
    assert ("Sales", "rule", "A1:A2 #x14-1") in gaps


def test_wrong_range_cannot_verify_the_linked_rule(bars: bytes) -> None:
    moved = _change(bars, (b">A1:A2</xm:sqref>", b">C1:C2</xm:sqref>"))
    before, after, gaps = compare_fields(bars, moved)
    assert _RULE in gaps and _RULE not in before and _RULE not in after
    with pytest.raises(ValueError, match="Sales!A1:A2"):
        snapshot(moved)


@pytest.mark.parametrize("mismatch", [False, True])
async def test_check_edit_reports_negative_bar_change(
    tmp_path: Path, bars: bytes, monkeypatch: pytest.MonkeyPatch, mismatch: bool
) -> None:
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "packages/coscribe-mcp/src")
    )
    from coscribe_mcp.server import create_server
    from mcp.shared.memory import create_connected_server_and_client_session

    before, after = tmp_path / "sales-x14-bars.xlsx", tmp_path / "candidate.xlsx"
    candidate = _change(bars, _CELL, _MODERN)
    if mismatch:
        candidate = _change(candidate, (b">A1:A2</xm:sqref>", b">C1:C2</xm:sqref>"))
    before.write_bytes(bars)
    after.write_bytes(candidate)
    async with create_connected_server_and_client_session(
        create_server(tmp_path, writable=True)
    ) as session:
        result = await session.call_tool(
            "check_edit",
            {
                "before": before.name,
                "after": after.name,
                "scope": [{"sheet": "Sales", "cell": "B2", "field": "value"}],
            },
        )
    assert not result.isError and result.structuredContent
    receipt = result.structuredContent["receipt"]
    assert receipt["requested"] == ["cell Sales!B2"]
    if mismatch:
        assert receipt["unverified"] == ["rule Sales!A1:A2 #1: ambiguous_x14_rule"]
    else:
        assert receipt["collateral"] == ["rule Sales!A1:A2 #1"]
        assert receipt["unverified"] == []
    assert (before.read_bytes(), after.read_bytes()) == (bars, candidate)
