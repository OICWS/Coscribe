"""Run with the three Excel files linked in docs/log/2026-12-29-office-xml-compat.md.

These workbooks contain local paths. Keep the originals outside the repository
and run this check offline against either the workspace or an installed wheel.
"""

from __future__ import annotations

import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from coscribe_xlsx import CellReplacement, edit_copy, inspect_file
from lxml import etree

_FIRST = "xl/worksheets/sheet1.xml"
_SECOND = "xl/worksheets/sheet2.xml"
_CHART = "xl/charts/chart1.xml"


def _check(
    source: Path, revision: str, op: CellReplacement, changes: dict[str, tuple[bytes, bytes]]
) -> None:
    assert sha256(source.read_bytes()).hexdigest() == revision, source.name
    page = inspect_file(source, op.sheet, op.cell)
    assert page.revision == revision and page.cells[0].value == op.old_value
    with TemporaryDirectory() as folder:
        target = Path(folder) / source.name
        result = edit_copy(source, target, revision, [op])
        assert sha256(source.read_bytes()).hexdigest() == revision
        assert sha256(target.read_bytes()).hexdigest() == result.revision
        assert inspect_file(target, op.sheet, op.cell).cells[0].value == op.new_value
        with ZipFile(source) as before, ZipFile(target) as after:
            assert before.namelist() == after.namelist()
            assert {
                p for p in before.namelist() if before.read(p) != after.read(p)
            } == changes.keys()
            for part, (old, new) in changes.items():
                original = etree.tostring(etree.fromstring(before.read(part)))
                saved = etree.tostring(etree.fromstring(after.read(part)))
                assert original.count(old) == 1 and saved == original.replace(old, new), part
    print(f"Verified {source.name} at {op.sheet}!{op.cell}")


if __name__ == "__main__":
    root = Path(sys.argv[1])
    _check(
        root / "NST-EST2023-POP.xlsx",
        "aec49456a006a06bdaba1ec90f032e0412617da40cdda26709074fbc6bb528e6",
        CellReplacement("NST-EST2023-POP", "B5", 331464948, 331464949),
        {_FIRST: (b'<c r="B5" s="5"><v>331464948</v>', b'<c r="B5" s="5"><v>331464949</v>')},
    )
    _check(
        root / "ValidationWithSheetReference.xlsx",
        "08f451ea8947b8ef39b725cbdec79675a05cbb7076f9d713212100e559cd5c56",
        CellReplacement("ValuesSheet", "A2", "RefValue 2", "Revised"),
        {
            _SECOND: (
                b'<c r="A2" t="s"><v>6</v></c>',
                b'<c r="A2" t="inlineStr"><is><t xml:space="preserve">Revised</t></is></c>',
            )
        },
    )
    _check(
        root / "chartTitle_withTitle.xlsx",
        "586c174285621c081020da523c4a814a9ad62b75d86f49276faa1b6036919395",
        CellReplacement("Sheet1", "B1", 7.2, 8.2),
        {
            _FIRST: (b'<c r="B1"><v>7.2</v>', b'<c r="B1"><v>8.2</v>'),
            _CHART: (b'<c:pt idx="0"><c:v>7.2</c:v>', b'<c:pt idx="0"><c:v>8.2</c:v>'),
        },
    )
