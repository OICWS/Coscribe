"""Refuse unrelated scopes and invalid packages before reporting any differences."""

from pathlib import Path
from zipfile import ZipFile

import pytest
from coscribe_mcp import office_inputs
from coscribe_mcp.server import create_server
from mcp.shared.memory import create_connected_server_and_client_session
from openpyxl import Workbook

pytestmark = pytest.mark.anyio


async def test_invalid_packages_and_read_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    book = Workbook()
    book.active["A1"] = "private document contents"
    path = tmp_path / "good.xlsx"
    book.save(path)
    original = path.read_bytes()
    (tmp_path / "renamed.docx").write_bytes(original)
    (tmp_path / "invalid.xlsx").write_bytes(b"not a zip file")
    with ZipFile(path) as src, ZipFile(tmp_path / "duplicate.xlsx", "w") as dst:
        for name in src.namelist():
            dst.writestr(name, src.read(name))
        with pytest.warns(UserWarning, match="Duplicate name"):
            dst.writestr("xl/workbook.xml", b"duplicate")

    server = create_server(tmp_path, writable=True)
    async with create_connected_server_and_client_session(server) as session:

        async def refused(before: str, after: str, reason: str) -> None:
            result = await session.call_tool(
                "check_edit", {"before": before, "after": after, "scope": []}
            )
            assert result.isError and reason in str(result.content)
            assert "private document contents" not in str(result.content)

        await refused(path.name, "renamed.docx", "same format")
        await refused("renamed.docx", "renamed.docx", "does not match")
        await refused(path.name, "invalid.xlsx", "Could not compare")
        await refused(path.name, "duplicate.xlsx", "Duplicate")
        monkeypatch.setattr(office_inputs, "_MAX_EXPANDED_BYTES", len(original))
        await refused(path.name, path.name, "expanded")
        monkeypatch.setattr(office_inputs, "MAX_FILE_BYTES", len(original) - 1)
        await refused(path.name, path.name, "read limit")
    assert path.read_bytes() == original


async def test_scope_is_typed_and_bound_against_the_original(tmp_path: Path):
    book = Workbook()
    sheet = book.active
    sheet["B4"] = 7
    book.save(tmp_path / "before.xlsx")
    sheet["C4"] = 9
    book.save(tmp_path / "after.xlsx")
    server = create_server(tmp_path, writable=True)
    async with create_connected_server_and_client_session(server) as session:
        args = {"before": "before.xlsx", "after": "after.xlsx"}
        target = {"sheet": "Sheet", "cell": "B4", "field": "value"}
        for bad in (
            {**target, "field": "recalculated"},
            {**target, "cell": "XFE1"},
            {**target, "cell": "B4:C4"},
            {**target, "allowed": ["xl/workbook.xml"]},
            {"anchor": "Draft", "field": "text"},
        ):
            assert (await session.call_tool("check_edit", {**args, "scope": [bad]})).isError

        result = await session.call_tool(
            "check_edit", {**args, "scope": [target, {**target, "cell": "C4"}]}
        )
        assert not result.isError
        receipt = result.structuredContent["receipt"]
        assert receipt["requested"] == []
        assert receipt["unchanged"] == ["cell Sheet!B4"]
        assert receipt["collateral"] == ["cell Sheet!C4"]
        assert receipt["unverified"] == ["Missing Excel cell at target 2"]
