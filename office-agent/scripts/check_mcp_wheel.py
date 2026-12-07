"""Verify the standalone MCP wheel from an environment without CoScribe."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import shutil
from importlib.metadata import metadata
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "frontend/tests/e2e/fixtures/sample.pdf"


async def check() -> None:
    assert importlib.util.find_spec("coscribe") is None
    manifest = json.loads((ROOT / "src/server.json").read_text(encoding="utf-8"))
    (package,) = manifest["packages"]
    installed = metadata(package["identifier"])
    assert installed["Version"] == package["version"] == manifest["version"]
    assert f"mcp-name: {manifest['name']}" in str(installed.get_payload())
    command = shutil.which("coscribe-mcp")
    assert command is not None, "The standalone package did not install its command"

    with TemporaryDirectory(prefix="coscribe mcp ") as directory:
        shutil.copyfile(FIXTURE, Path(directory) / "review notes.pdf")
        parameters = StdioServerParameters(command=command, args=["--root", directory])
        async with (
            stdio_client(parameters) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            tools = {tool.name for tool in (await session.list_tools()).tools}
            assert tools == {
                "list_files",
                "read_pdf",
                "read_docx",
                "read_xlsx",
                "read_pptx",
                "read_text",
            }, tools
            listed = await session.call_tool("list_files", {})
            assert not listed.isError and listed.structuredContent == {
                "entries": [{"name": "review notes.pdf", "directory": False}],
                "next_offset": None,
            }, listed
            page = await session.call_tool(
                "read_pdf", {"path": "review notes.pdf", "start_page": 2, "page_count": 1}
            )
            assert not page.isError and page.structuredContent == {
                "pages": [{"page": 2, "text": "Page two", "truncated": False}],
            }, page
    print("Standalone wheel discovered the sample PDF and read page 2 over stdio.")


if __name__ == "__main__":
    asyncio.run(check())
