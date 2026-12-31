"""Offline regression for Excel's WithTwoCharts.xlsx and WithThreeCharts.xlsx from Apache POI.

Pass the original workbook as the only argument. See the shared formula log
for the pinned source. The fixture stays outside the repository.
"""

from __future__ import annotations

import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from coscribe_xlsx import CellReplacement, edit_copy, inspect_file

_TWO = "7d29c92e9f7968a5bc9ec076458785295c24d13916b02b8a467c0a8fd013cddd"
_THREE = "629b69bd250d9b4e173eb2088eb80b656b7748b0287cd7b0df0c2dc22c6af7b0"
_SHEET = "xl/worksheets/sheet1.xml"


def _body(data: bytes) -> bytes:
    # Excel and lxml quote the XML declaration differently.
    return data.partition(b"?>")[2].lstrip(b"\r\n")


def check(source: Path) -> None:
    revision = sha256(source.read_bytes()).hexdigest()
    assert revision in {_TWO, _THREE}
    chart_part = "xl/charts/chart2.xml" if revision == _TWO else "xl/charts/chart3.xml"
    formula = b"<f>D3*D3</f>" if revision == _TWO else b'<f t="shared" si="0"/>'
    page = inspect_file(source, "Sheet1", "D3:E3")
    assert page.revision == revision and page.cells[0].value == 7
    assert page.cells[1].formula == "=D3*D3"
    with TemporaryDirectory() as folder:
        target = Path(folder) / "edited.xlsx"
        result = edit_copy(source, target, revision, [CellReplacement("Sheet1", "D3", 7, 11)])
        assert sha256(source.read_bytes()).hexdigest() == revision
        assert sha256(target.read_bytes()).hexdigest() == result.revision
        assert set(result.changed_members) == {_SHEET, chart_part}
        with ZipFile(source) as before, ZipFile(target) as after:
            assert before.namelist() == after.namelist()
            for part in before.namelist():
                if part not in {_SHEET, chart_part}:
                    assert before.read(part) == after.read(part), part
            sheet = _body(before.read(_SHEET))
            old = b'<c r="D3"><v>7</v></c><c r="E3">' + formula + b"<v>49</v></c>"
            new = b'<c r="D3"><v>11</v></c><c r="E3">' + formula + b"<v>121</v></c>"
            assert sheet.count(old) == 1 and _body(after.read(_SHEET)) == sheet.replace(old, new)
            chart = _body(before.read(chart_part))
            for old_value, new_value in ((7, 11), (49, 121)):
                point = '<c:pt idx="2"><c:v>{}</c:v></c:pt>'
                old = point.format(old_value).encode()
                assert chart.count(old) == 1
                chart = chart.replace(old, point.format(new_value).encode())
            assert _body(after.read(chart_part)) == chart


if __name__ == "__main__":
    check(Path(sys.argv[1]))
    print("Verified D3, the result E3, both chart points and every other part.")
