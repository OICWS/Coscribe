"""Public comparison contract, independent of the writer and calculator."""

import re
from collections.abc import Callable
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from coscribe_xlsx import Scope, snapshot
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference


def test_snapshot_reads_cells_widths_and_charts_from_bytes() -> None:
    book = Workbook()
    sheet = book.active
    sheet["A1"] = 7
    sheet.column_dimensions["A"].width = 22
    chart = BarChart()
    chart.add_data(Reference(sheet, min_col=1, min_row=1))
    sheet.add_chart(chart, "D4")
    output = BytesIO()
    book.save(output)

    fields = snapshot(output.getvalue())

    assert fields["Sheet", "cell", "A1"] == ("n", 7)
    assert fields["Sheet", "width", "A"] == 22
    assert ("Sheet", "chart", "D4") in fields


def test_only_the_requested_field_can_change(tmp_path: Path) -> None:
    book = Workbook()
    sheet = book.active
    sheet.append([7, "=A1*2"])
    before, after = tmp_path / "before.xlsx", tmp_path / "after.xlsx"
    book.save(before)
    sheet["A1"] = 8
    sheet["A1"].number_format = "0.00"
    book.save(after)
    original = before.read_bytes(), after.read_bytes()
    scope = Scope(snapshot(before), requested={("Sheet", "cell", "A1")})
    report = scope.differences(snapshot(after))
    assert report.requested == ["cell Sheet!A1"]
    assert report.collateral == ["style Sheet!A1"]
    assert report.unverified == {("Sheet", "recalculated", "B1"): "missing_formula_cache"}
    assert report.allowed_consequences == []
    assert (before.read_bytes(), after.read_bytes()) == original


def test_changed_cache_is_not_proof_of_recalculation() -> None:
    key = ("Sheet", "recalculated", "B1")
    scope = Scope({key: ("n", "14")})
    after = {key: ("n", "16")}
    assert scope.differences(after).unverified == {
        ("Sheet", "recalculated", "B1"): "unchecked_cache"
    }
    assert scope.differences(after, verified_caches=True).allowed_consequences == [
        "recalculated Sheet!B1"
    ]
    assert scope.differences(scope.before).allowed_consequences == []
    stale = {**scope.before, ("Sheet", "cell", "A1"): ("n", 8)}
    assert scope.differences(stale).unverified == {key: "unchecked_cache"}


def test_missing_chart_cache_and_pivot_loss_are_both_reported() -> None:
    series = ("Data", "series", "D4 #1")
    before = {
        series: "A1:A3",
        ("Data", "chart cache", "D4 #1"): [1, 2, 3],
        ("Data", "pivot cache", "Sales"): frozenset({("Data", "Sales")}),
    }
    report = Scope(before).differences({series: "A1:A3"})
    assert report.collateral == ["pivot cache Data!Sales"]
    assert report.unverified == {("Data", "chart cache", "D4 #1"): "missing_chart_cache"}


def test_read_only_comparison_reports_new_errors_without_verifying_caches() -> None:
    changed = ("Sheet", "recalculated", "B1")
    existing = ("Sheet", "recalculated", "B2")
    scope = Scope({changed: ("n", "14"), existing: ("e", "#N/A")})
    after = {changed: ("e", "#DIV/0!"), existing: ("e", "#N/A")}

    report = scope.differences(after)

    assert report.new_errors == ["Sheet!B1 #DIV/0!"]
    assert report.unverified == {changed: "unchecked_cache", existing: "unchecked_cache"}
    assert report.allowed_consequences == []


def test_removed_cache_is_only_unverified_when_the_formula_survives() -> None:
    formula = ("Sheet", "cell", "C4")
    cache = ("Sheet", "recalculated", "C4")
    before = {formula: ("f", "=B4*2"), cache: ("n", "14")}
    report = Scope(before).differences({formula: before[formula]})
    assert report.unverified == {cache: "missing_formula_cache"}
    assert report.allowed_consequences == []


def test_ambiguous_charts_do_not_hide_independent_damage() -> None:
    from coscribe_xlsx import compare_fields

    book = Workbook()
    sheet = book.active
    sheet["B4"] = 7
    for _ in range(2):
        chart = BarChart()
        chart.add_data(Reference(sheet, min_col=2, min_row=4))
        sheet.add_chart(chart, "D4")
    source = BytesIO()
    book.save(source)
    sheet["B4"] = 9
    candidate = BytesIO()
    book.save(candidate)

    before, after, gaps = compare_fields(source.getvalue(), candidate.getvalue())
    assert gaps == {("Sheet", "chart", "D4"): "ambiguous_chart"}
    assert Scope(before).differences(after).collateral == ["cell Sheet!B4"]


def _parts(book: Workbook) -> dict[str, bytes]:
    out = BytesIO()
    book.save(out)
    with ZipFile(out) as package:
        return {name: package.read(name) for name in package.namelist()}


def _differences(before: dict[str, bytes], after: dict[str, bytes]) -> list[str]:
    from coscribe_xlsx import compare_fields

    def packed(parts: dict[str, bytes]) -> bytes:
        out = BytesIO()
        with ZipFile(out, "w") as package:
            for name, data in parts.items():
                package.writestr(name, data)
        return out.getvalue()

    old, new, _ = compare_fields(packed(before), packed(after))
    return Scope(old).differences(new).collateral


def _styled() -> dict[str, bytes]:
    from openpyxl.styles import Font

    book = Workbook()
    sheet = book.active
    sheet["A1"], sheet["A2"] = 1, datetime(2026, 1, 5, 9, 30)
    sheet.row_dimensions[3].font = Font(bold=True)
    sheet.column_dimensions["C"].font = Font(italic=True)
    chart = BarChart()
    chart.add_data(Reference(sheet, min_col=1, min_row=1))
    sheet.add_chart(chart, "D4")
    return _parts(book)


SHEET, STYLES, CHART = "xl/worksheets/sheet1.xml", "xl/styles.xml", "xl/charts/chart1.xml"


def _renumbered(parts: dict[str, bytes], keep: bool = True) -> dict[str, bytes]:
    """The same looks in another order, or with `keep` false, other looks under the numbers."""
    styles = parts[STYLES].decode()
    looks = re.search(r"(<cellXfs[^>]*>)(.*)(</cellXfs>)", styles, re.S)
    assert looks
    first, *rest = re.findall(r"<xf .*?</xf>|<xf [^>]*/>", looks[2], re.S)
    order = [first, *reversed(rest)]
    changed = {**parts, STYLES: styles.replace(looks[2], "".join(order)).encode()}
    if keep:
        last = len(rest) + 1
        changed[SHEET] = re.sub(
            rb' (s|style)="([1-9])"',
            lambda m: b' %s="%d"' % (m[1], last - int(m[2])),
            parts[SHEET],
        )
    return changed


def test_a_look_is_compared_by_what_it_says_and_not_by_its_number() -> None:
    before = _styled()
    after = _renumbered(before)
    assert before[SHEET] != after[SHEET]
    assert _differences(before, after) == []
    named = _differences(before, _renumbered(before, keep=False))
    assert {"row Sheet!3", "column Sheet!C"} <= set(named)


def test_a_new_cell_with_the_first_look_of_the_workbook_has_no_look_of_its_own() -> None:
    before = _styled()
    # Some programs spell the general format as one of their own.
    before[STYLES] = (
        before[STYLES].replace(
            b"<fonts",
            b'<numFmts count="1"><numFmt numFmtId="164" formatCode="GENERAL"/></numFmts><fonts',
            1,
        )
        if b"<numFmts" not in before[STYLES]
        else before[STYLES].replace(
            b"<numFmt ", b'<numFmt numFmtId="199" formatCode="GENERAL"/><numFmt ', 1
        )
    )
    number = b"164" if b'"164" formatCode="GENERAL"' in before[STYLES] else b"199"
    head, tail = before[STYLES].split(b"<cellXfs", 1)
    before[STYLES] = (
        head + b"<cellXfs" + tail.replace(b'numFmtId="0"', b'numFmtId="%s"' % number, 1)
    )
    after = {
        **before,
        SHEET: before[SHEET].replace(
            b"</sheetData>", b'<row r="9"><c r="A9"><v>1</v></c></row></sheetData>'
        ),
    }
    assert _differences(before, after) == ["cell Sheet!A9"]


@pytest.mark.parametrize(
    ("part", "change", "named"),
    [
        # openpyxl reads both moments as the same millisecond.
        (
            SHEET,
            lambda x: re.sub(rb"<v>46027\.3958\d*</v>", b"<v>46027.395833336</v>", x),
            ["cell Sheet!A2"],
        ),
        # Programs differ in the last digit of one moment.
        (SHEET, lambda x: re.sub(rb"<v>46027\.3958\d*</v>", b"<v>46027.39583333335</v>", x), []),
    ],
    ids=["another moment", "the same moment"],
)
def test_a_moment_is_compared_closer_than_a_millisecond(
    part: str, change: Callable[[bytes], bytes], named: list[str]
) -> None:
    before = _styled()
    after = {**before, part: change(before[part])}
    assert after != before
    assert _differences(before, after) == named


def test_the_number_format_and_the_style_part_of_a_chart_are_compared() -> None:
    before = _styled()
    cache = (
        b'<numCache><formatCode>0.00%</formatCode><ptCount val="1"/>'
        b'<pt idx="0"><v>1</v></pt></numCache></numRef>'
    )
    before[CHART] = before[CHART].replace(b"</numRef>", cache, 1)
    kind = b"http://schemas.microsoft.com/office/2011/relationships/chartStyle"
    before["xl/charts/_rels/chart1.xml.rels"] = (
        b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        b'<Relationship Id="rId1" Type="' + kind + b'" Target="style1.xml"/></Relationships>'
    )
    before["xl/charts/style1.xml"] = b'<style id="201"/>'
    assert _differences(before, dict(before)) == []
    plain = {**before, CHART: before[CHART].replace(b"0.00%", b"General")}
    assert _differences(before, plain) == ["chart number format Sheet!D4 #1"]
    other = {**before, "xl/charts/style1.xml": b'<style id="202"/>'}
    assert _differences(before, other) == ["chart part Sheet!D4"]
    moved = {k.replace("style1.xml", "style7.xml"): v for k, v in before.items()}
    links = "xl/charts/_rels/chart1.xml.rels"
    moved[links] = moved[links].replace(b"style1", b"style7")
    assert _differences(before, moved) == []


def test_a_change_of_the_look_every_plain_cell_has_is_named() -> None:
    before = _styled()
    head, tail = before[STYLES].split(b"<cellXfs", 1)
    after = {
        **before,
        STYLES: head + b"<cellXfs" + tail.replace(b'numFmtId="0"', b'numFmtId="9"', 1),
    }
    assert "style default" in _differences(before, after)
