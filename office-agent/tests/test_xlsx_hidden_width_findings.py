"""Layout findings apply to cells the reader can see; formula errors still apply to all."""

from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook

from coscribe.tools import _check_document


@pytest.mark.parametrize("hidden", [True, False])
def test_hidden_areas_do_not_need_widening_but_formula_errors_remain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, hidden: bool
) -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Sales"
    sheet["B1"] = 123456789
    sheet["B2"], sheet["C2"] = "Long helper label", 123456789
    sheet["B4"] = "=1/0"
    sheet["E1"], sheet["E3"] = 123456789, 123456789
    sheet["E4"], sheet["F4"] = "Long visible label", "neighbour"
    sheet.column_dimensions.group("B", "C", hidden=hidden)
    sheet.column_dimensions["B"].width = 4
    sheet.column_dimensions["E"].width = 4
    sheet.row_dimensions[3].hidden = hidden
    path = tmp_path / "report.xlsx"
    book.save(path)
    original = path.read_bytes()
    monkeypatch.setattr(_check_document, "lay_out_as_pdf", lambda *_: None)
    (check,) = _check_document.build_check_document_tools(tmp_path, state_dir=tmp_path / ".state")
    report: dict[str, Any] = check(path=path.name)
    findings = [(f["where"].get("cell"), f["problem"]) for f in report["findings"]]
    widths = {c for c, p in findings if "prints as ###" in p or "text is cut off" in p}
    expected = {"E1", "E4"} if hidden else {"B1", "B2", "C2", "E1", "E3", "E4"}
    # A formula error can itself be too long in a visible and narrow column.
    assert widths - {"B4"} == expected
    assert ("B4", "the formula shows #DIV/0!") in findings
    if hidden:
        assert "B4" not in widths
    assert path.read_bytes() == original
