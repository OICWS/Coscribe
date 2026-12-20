"""One read-only worksheet contract on both server transports."""

from __future__ import annotations

import sys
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
