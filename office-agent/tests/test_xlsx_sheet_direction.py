"""A requested cell edit does not authorize a change to the sheet's reading direction."""

from copy import copy
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import pytest
from coscribe_xlsx import Scope, compare_fields
from openpyxl import Workbook, load_workbook


def _sales(rtl: bool | None = True) -> bytes:
    book = Workbook()
    sales = book.active
    assert sales is not None
    sales.title = "Sales"
    sales["B2"] = 3
    sales.sheet_view.rightToLeft = rtl
    book.create_sheet("Archive")["A1"] = "prior quarter"
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def _candidate(source: bytes, change: str) -> bytes:
    if change == "identical":
        return source
    book = load_workbook(BytesIO(source))
    sales = book["Sales"]
    sales["B2"] = 125
    if change == "ltr":
        sales.sheet_view.rightToLeft = False
    elif change == "freeze":
        sales.freeze_panes = "A2"
    elif change == "archive":
        book["Archive"]["A1"] = "new quarter"
    output = BytesIO()
    book.save(output)
    return output.getvalue()


@pytest.mark.parametrize(
    "change, collateral",
    [
        ("identical", []),
        ("value", []),
        ("ltr", ["direction Sales"]),
        ("freeze", ["freeze Sales"]),
        ("archive", ["cell Archive!A1"]),
    ],
)
def test_sales_direction(change: str, collateral: list[str]) -> None:
    source = _sales()
    candidate = _candidate(source, change)
    sales = load_workbook(BytesIO(candidate))["Sales"]
    assert sales.sheet_view.rightToLeft is (change != "ltr")
    assert sales["B2"].value == (3 if change == "identical" else 125)
    before, after, gaps = compare_fields(source, candidate)
    scope = Scope(before)
    assert scope.request_cell("Sales", "B2", "value")
    report = scope.differences(after)
    assert report.requested == ([] if change == "identical" else ["cell Sales!B2"])
    assert report.collateral == collateral
    assert not gaps and not report.unverified and not report.allowed_consequences


def test_default_direction_equals_explicit_left_to_right() -> None:
    source = _sales(None)
    candidate = _candidate(source, "ltr")
    assert load_workbook(BytesIO(source))["Sales"].sheet_view.rightToLeft is None
    assert load_workbook(BytesIO(candidate))["Sales"].sheet_view.rightToLeft is False
    before, after, gaps = compare_fields(source, candidate)
    scope = Scope(before)
    assert scope.request_cell("Sales", "B2", "value")
    report = scope.differences(after)
    assert report.requested == ["cell Sales!B2"]
    assert not report.collateral and not report.unverified and not gaps


def test_direction_in_a_second_window() -> None:
    book = load_workbook(BytesIO(_sales()))
    book.views.append(copy(book.views[0]))
    sales = book["Sales"]
    window = copy(sales.sheet_view)
    window.workbookViewId = 1
    sales.views.sheetView.append(window)
    source, candidate = BytesIO(), BytesIO()
    book.save(source)
    window.rightToLeft = False
    book.save(candidate)
    before, after, gaps = compare_fields(source.getvalue(), candidate.getvalue())
    assert not gaps
    assert Scope(before).differences(after).collateral == ["direction Sales"]


@pytest.mark.parametrize("change", ["value", "ltr"])
async def test_check_edit_sheet_direction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "packages/coscribe-mcp/src")
    )
    from coscribe_mcp.server import create_server
    from mcp.shared.memory import create_connected_server_and_client_session

    source, candidate = tmp_path / "sales-sheet-direction.xlsx", tmp_path / "candidate.xlsx"
    source.write_bytes(_sales())
    digest = sha256(source.read_bytes()).hexdigest()
    candidate.write_bytes(_candidate(source.read_bytes(), change))
    async with create_connected_server_and_client_session(
        create_server(tmp_path, writable=True)
    ) as session:
        result = await session.call_tool(
            "check_edit",
            {
                "before": source.name,
                "after": candidate.name,
                "scope": [{"sheet": "Sales", "cell": "B2", "field": "value"}],
            },
        )
    assert not result.isError and result.structuredContent
    receipt = result.structuredContent["receipt"]
    assert receipt["before_sha256"] == sha256(source.read_bytes()).hexdigest() == digest
    assert receipt["requested"] == ["cell Sales!B2"]
    assert receipt["collateral"] == (["direction Sales"] if change == "ltr" else [])
    assert not receipt["unverified"]
