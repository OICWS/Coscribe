"""An Excel cell edit does not authorize changes to repeat print columns."""

from hashlib import sha256
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook


@pytest.mark.parametrize(
    ("columns", "collateral"),
    [("$A:$B", []), ("$C:$D", ["print Archive"])],
    ids=["same-columns", "changed-columns"],
)
async def test_check_edit_repeat_print_columns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, columns: str, collateral: list[str]
) -> None:
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "packages/coscribe-mcp/src")
    )
    from coscribe_mcp.server import create_server
    from mcp.shared.memory import create_connected_server_and_client_session

    source = tmp_path / "source.xlsx"
    candidate = tmp_path / "candidate.xlsx"
    book = Workbook()
    sales = book.active
    assert sales is not None
    sales.title = "Sales"
    sales["B2"] = 3
    archive = book.create_sheet("Archive")
    archive["A1"] = "previous quarter"
    archive.print_title_rows = "1:2"
    archive.print_title_cols = "A:B"
    book.save(source)

    edited = load_workbook(source)
    edited["Sales"]["B2"] = 125
    edited["Archive"].print_title_cols = columns
    edited.save(candidate)
    saved = load_workbook(candidate)
    assert saved["Archive"].print_title_cols == columns
    assert saved["Archive"].print_title_rows == "$1:$2"
    original_bytes, candidate_bytes = source.read_bytes(), candidate.read_bytes()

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
    assert receipt["requested"] == ["cell Sales!B2"]
    assert receipt["collateral"] == collateral
    assert not receipt["allowed"] and not receipt["unverified"] and not receipt["unchanged"]
    assert receipt["before_sha256"] == sha256(original_bytes).hexdigest()
    assert receipt["after_sha256"] == sha256(candidate_bytes).hexdigest()
    assert source.read_bytes() == original_bytes
    assert candidate.read_bytes() == candidate_bytes
