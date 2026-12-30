"""Both transports can read stored cells. Only a local client can edit a copy."""

from __future__ import annotations

import sys
from hashlib import sha256
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from coscribe_mcp.http import authenticated_app
from coscribe_mcp.server import create_server
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openpyxl import Workbook
from starlette.testclient import TestClient


@pytest.fixture
def budget(tmp_path: Path) -> Path:
    root = tmp_path / "shared"
    root.mkdir()
    book = Workbook()
    sales = book.create_sheet("Sales", 0)
    sales["B2"] = 130
    sales["C2"] = "=B2+1"
    sales["D2"] = "=B2-1"
    outside = tmp_path / "budget.xlsx"
    book.save(outside)
    path = root / outside.name
    # The cache intentionally disagrees with the formula. A read cannot certify it.
    with ZipFile(outside) as source, ZipFile(path, "w") as output:
        for part in source.infolist():
            data = source.read(part)
            if part.filename == "xl/worksheets/sheet1.xml":
                data = data.replace(b"<v></v>", b"<v>99</v>", 1)
            output.writestr(part, data)
    return path


def _assert_range(result: dict[str, Any]) -> None:
    assert result["sheet"] == "Sales"
    b, c, d = result["cells"]
    assert (b["address"], b["value"], b["formula"]) == ("B2", 130, None)
    assert (c["address"], c["formula"], c["cached_value"], c["cache_status"]) == (
        "C2",
        "=B2+1",
        99,
        "unverified",
    )
    assert (d["address"], d["formula"], d["cached_value"], d["cache_status"]) == (
        "D2",
        "=B2-1",
        None,
        "missing",
    )


_READ = {"path": "budget.xlsx", "sheet": "Sales", "range": "B2:D2"}
_REFUSED = [dict(_READ, path="../budget.xlsx"), dict(_READ, range="A1:Z100")]


@pytest.mark.anyio
async def test_stdio_reads_sales_without_recalculating(budget: Path) -> None:
    original = budget.read_bytes()
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "coscribe_mcp.server", "--root", str(budget.parent)]
    )
    async with (
        stdio_client(params) as (reader, writer),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        listing = await session.call_tool("read_sheet", {"path": budget.name})
        assert listing.structuredContent and listing.structuredContent["sheets"] == [
            "Sales",
            "Sheet",
        ]
        result = await session.call_tool("read_sheet", _READ)
        assert not result.isError and result.structuredContent, result
        _assert_range(result.structuredContent)
        for arguments in _REFUSED:
            assert (await session.call_tool("read_sheet", arguments)).isError
    assert budget.read_bytes() == original


@pytest.mark.anyio
async def test_stdio_edits_only_inspected_inputs_in_a_new_workbook(budget: Path) -> None:
    root = budget.parent
    workbook = Workbook()
    sales = workbook.create_sheet("Sales", 0)
    sales.append(["001", 1, True, 2.5, "clear", "=B1*2"])
    source = root / "inputs.xlsx"
    workbook.save(source)
    original = source.read_bytes()
    sales.protection.sheet = True
    workbook.save(root / "protected.xlsx")
    area = {"path": source.name, "sheet": "Sales", "range": "A1:G1"}
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "coscribe_mcp.server", "--root", str(root)]
    )
    async with (
        stdio_client(params) as (reader, writer),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        listing = await session.call_tool("inspect_xlsx", {"path": source.name})
        assert listing.structuredContent and listing.structuredContent["sheets"] == [
            "Sales",
            "Sheet",
        ]
        page = await session.call_tool("inspect_xlsx", area)
        assert not page.isError and page.structuredContent, page
        data = page.structuredContent
        revision = sha256(original).hexdigest()
        assert data["revision"] == listing.structuredContent["revision"] == revision
        cells = data["cells"]
        assert cells[0]["value"] == "001" and cells[0]["number_format"] == "General"
        assert cells[2]["value"] is True and cells[5]["formula"] == "=B1*2"
        assert all(c["reason"] for c in cells[5:])
        new = ["=literal", 2.75, False, "001", None]
        ops = [
            {"sheet": "Sales", "cell": c["address"], "old_value": c["value"], "new_value": v}
            for c, v in zip(cells[:5], new, strict=True)
        ]
        request = {
            "path": source.name,
            "output": "copy.xlsx",
            "revision": revision,
            "operations": ops,
        }
        for invalid in (*_REFUSED, {**area, "sheet": "sales"}, {"path": "protected.xlsx"}):
            assert (await session.call_tool("inspect_xlsx", invalid)).isError
        for invalid, reason in (
            ({"output": source.name}, "already exists"),
            ({"output": "../other.xlsx"}, "relative path"),
            ({"output": "book.xlsm"}, ".xlsx"),
            ({"path": "../budget.xlsx"}, "relative path"),
            ({"revision": "0" * 64}, "file changed"),
            ({"path": "protected.xlsx"}, "file changed"),
            ({"operations": [*ops, ops[0]]}, "Duplicate"),
            ({"operations": [{**ops[1], "old_value": True}]}, "Old value mismatch"),
            ({"operations": [{**ops[0], "old_value": 1}]}, "Old value mismatch"),
            ({"operations": [ops[0], {**ops[1], "cell": "F1"}]}, "Formula"),
            ({"operations": [{**ops[1], "cell": "G1"}]}, "No existing input"),
            ({"operations": [{**ops[0], "style": "bold"}]}, ""),
            ({"operations": [{**ops[0], "new_value": ["bad"]}]}, ""),
            ({"operations": [ops[0]] * 101}, ""),
            ({"operations": []}, ""),
        ):
            result = await session.call_tool("edit_xlsx", {**request, **invalid})
            assert result.isError and reason in str(result.content), result
            assert not (root / "copy.xlsx").exists() and not (root.parent / "other.xlsx").exists()
        saved = await session.call_tool("edit_xlsx", request)
        assert not saved.isError and saved.structuredContent, saved
        report = saved.structuredContent
        assert report["path"] == "copy.xlsx" and report["source_revision"] == revision
        assert report["receipt"]["allowed_consequences"] == ["recalculated Sales!F1"]
        assert report["receipt"]["collateral"] == []
        copy = root / report["path"]
        before = copy.read_bytes()
        assert (await session.call_tool("edit_xlsx", request)).isError
        assert copy.read_bytes() == before and source.read_bytes() == original
        read = await session.call_tool("inspect_xlsx", {**area, "path": report["path"]})
        assert read.structuredContent
        assert (
            read.structuredContent["revision"] == report["revision"] == sha256(before).hexdigest()
        )
        observed = read.structuredContent["cells"]
        assert [c["value"] for c in observed[:5]] == new
        assert observed[0]["formula"] is None and observed[2]["value"] is False
        assert observed[5]["formula"] == "=B1*2"
        locked = root / "protected.xlsx"
        protected = locked.read_bytes()
        denied = await session.call_tool(
            "edit_xlsx",
            {
                **request,
                "path": locked.name,
                "revision": sha256(protected).hexdigest(),
                "output": "unlocked.xlsx",
            },
        )
        assert denied.isError and "protected" in str(denied.content)
        assert locked.read_bytes() == protected and not (root / "unlocked.xlsx").exists()


@pytest.mark.anyio
async def test_unexpected_excel_errors_hide_local_paths_and_cell_text(
    budget: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import coscribe_xlsx
    from mcp.server.fastmcp.exceptions import ToolError

    def unavailable(*args: Any) -> None:
        raise OSError(f"private text from {budget}")

    monkeypatch.setattr(coscribe_xlsx, "inspect_file", unavailable)
    monkeypatch.setattr(coscribe_xlsx, "edit_copy", unavailable)
    server = create_server(budget.parent, writable=True)
    args = {
        "path": budget.name,
        "output": "missing.xlsx",
        "revision": sha256(budget.read_bytes()).hexdigest(),
        "operations": [{"sheet": "Sales", "cell": "B2", "old_value": 130, "new_value": 131}],
    }
    for name, request in (("inspect_xlsx", _READ), ("edit_xlsx", args)):
        with pytest.raises(ToolError, match="Excel") as raised:
            await server.call_tool(name, request)
        assert "private text" not in str(raised.value) and str(budget) not in str(raised.value)
    assert not (budget.parent / "missing.xlsx").exists()


def test_http_reads_sales_only_with_authentication(budget: Path) -> None:
    original = budget.read_bytes()
    with TestClient(
        authenticated_app(create_server(budget.parent), "test-token"),
        base_url="http://127.0.0.1:8765",
    ) as client:
        client.headers["Accept"] = "application/json, text/event-stream"

        def call(arguments: dict[str, str]) -> Any:
            return client.post(
                "/mcp",
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "read_sheet", "arguments": arguments},
                },
            )

        assert call(_READ).status_code == 401
        client.headers["Authorization"] = "Bearer test-token"
        _assert_range(call(_READ).json()["result"]["structuredContent"])
        for arguments in _REFUSED:
            assert call(arguments).json()["result"]["isError"]
    assert budget.read_bytes() == original
