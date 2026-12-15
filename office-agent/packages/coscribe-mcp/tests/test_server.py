"""The standalone server over its public entry points: stdio as a client starts it, and HTTP."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from coscribe_mcp.http import authenticated_app
from coscribe_mcp.server import create_server
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from reportlab.pdfgen.canvas import Canvas
from starlette.testclient import TestClient


def _make_pdf(path: Path, *texts: str) -> None:
    canvas = Canvas(str(path))
    for text in texts:
        canvas.drawString(80, 700, text)
        canvas.showPage()
    canvas.save()


@pytest.mark.anyio
async def test_stdio_reads_page_text_and_enforces_its_root(tmp_path: Path) -> None:
    root = tmp_path / "docs"
    root.mkdir()
    _make_pdf(root / "minutes.pdf", "Project notes", "Decision: approve the pilot")
    (root / "broken.pdf").write_bytes(b"not a PDF")
    outside = tmp_path / "outside.pdf"
    _make_pdf(outside, "Outside")
    try:
        (root / "link.pdf").symlink_to(outside)
    except OSError:
        link = []
    else:
        link = ["link.pdf"]

    parameters = StdioServerParameters(
        command=sys.executable, args=["-m", "coscribe_mcp.server", "--root", str(root)]
    )
    async with (
        stdio_client(parameters) as (reader, writer),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        tools = {tool.name: tool for tool in (await session.list_tools()).tools}
        assert set(tools) == {"list_files", "read_pdf", "build_deck", "check_deck"}
        assert {name for name, tool in tools.items() if not tool.annotations.readOnlyHint} == {
            "build_deck"
        }
        result = await session.call_tool(
            "read_pdf", {"path": "minutes.pdf", "start_page": 2, "page_count": 1}
        )
        assert not result.isError
        assert result.structuredContent == {
            "pages": [
                {
                    "page": 2,
                    "text": "Decision: approve the pilot",
                    "truncated": False,
                    "cjk_radicals": False,
                }
            ]
        }
        for path in ("../outside.pdf", str(outside), *link):
            denied = await session.call_tool("read_pdf", {"path": path})
            assert denied.isError
        for output in ("../escaped.pptx", str(tmp_path / "absolute.pptx")):
            assert (await session.call_tool("build_deck", {"pages": ".", "output": output})).isError
        assert (await session.call_tool("check_deck", {"path": "../escaped.pptx"})).isError
        broken = await session.call_tool("read_pdf", {"path": "broken.pdf"})
        assert broken.isError
        too_many = await session.call_tool("read_pdf", {"path": "minutes.pdf", "page_count": 21})
        assert too_many.isError


def test_http_requires_the_bearer_token_and_lists_only_readable_files(tmp_path: Path) -> None:
    _make_pdf(tmp_path / "a.pdf", "One")
    _make_pdf(tmp_path / "b.pdf", "Two")
    (tmp_path / "notes.md").write_text("Not an engine's format\n", encoding="utf-8")
    (tmp_path / "sub").mkdir()

    token = "test-only-secret"
    with TestClient(
        authenticated_app(create_server(tmp_path), token), base_url="http://127.0.0.1:8765"
    ) as client:

        def rpc(method: str, params: dict[str, object], key: str | None = token) -> Any:
            headers = {"Accept": "application/json, text/event-stream"}
            if key is not None:
                headers["Authorization"] = f"Bearer {key}"
            return client.post(
                "/mcp",
                headers=headers,
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            )

        assert rpc("tools/list", {}, None).status_code == 401
        assert rpc("tools/list", {}, "wrong").status_code == 401

        def call(name: str, **arguments: object) -> dict[str, object]:
            response = rpc("tools/call", {"name": name, "arguments": arguments})
            assert response.status_code == 200
            assert response.headers["Cache-Control"] == "no-store"
            result = response.json()["result"]
            assert result.get("isError") is False, result
            content: dict[str, object] = result["structuredContent"]
            return content

        assert rpc(
            "tools/call", {"name": "build_deck", "arguments": {"pages": ".", "output": "out.pptx"}}
        ).json()["result"]["isError"]
        first = call("list_files", limit=2)
        assert first["entries"] == [
            {"name": "sub", "directory": True},
            {"name": "a.pdf", "directory": False},
        ]
        second = call("list_files", offset=first["next_offset"])
        assert second == {"entries": [{"name": "b.pdf", "directory": False}], "next_offset": None}
        assert call("read_pdf", path="b.pdf")["pages"] == [
            {"page": 1, "text": "Two", "truncated": False, "cjk_radicals": False}
        ]
