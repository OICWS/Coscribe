"""Verify the standalone wheels (engine and adapter) from an environment without the app."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import re
import shutil
from hashlib import sha256
from importlib.metadata import metadata, version
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from coscribe_mcp.http import authenticated_app
from coscribe_mcp.server import create_server
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from starlette.testclient import TestClient

PACKAGE = Path(__file__).resolve().parents[1]
FIXTURE = PACKAGE.parents[1] / "frontend/tests/e2e/fixtures/sample.pdf"


async def _pdf_check(session: ClientSession, root: Path) -> None:
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject

    source = root / "review notes.pdf"
    target = root / "revised.pdf"
    before = source.read_bytes()
    writer = PdfWriter(clone_from=PdfReader(source))
    args = {"before": source.name, "after": target.name, "scope": [{"page": 2, "field": "content"}]}
    for index in (1, 0):
        stream = DecodedStreamObject()
        stream.set_data(b"10 10 50 2 re f")
        writer.pages[index][NameObject("/Contents")] = writer._add_object(stream)
        writer.write(target)
        candidate = target.read_bytes()
        result = await session.call_tool("check_edit", args)
        assert not result.isError and result.structuredContent, result
        receipt = result.structuredContent["receipt"]
        assert receipt["requested"] == ["page 2"]
        assert receipt["unverified"] == (["page order"] if index == 0 else [])
        assert receipt["collateral"] == (["page 1"] if index == 0 else [])
        refused = await session.call_tool("check_edit", {**args, "before": str(FIXTURE)})
        assert refused.isError
        assert source.read_bytes() == before and target.read_bytes() == candidate


def _word_file(source: Path, body: str) -> None:
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    package = "http://schemas.openxmlformats.org/package/2006"
    with ZipFile(source, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            f'<Types xmlns="{package}/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
            'relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        )
        archive.writestr(
            "_rels/.rels",
            f'<Relationships xmlns="{package}/relationships">'
            f'<Relationship Id="r1" Type="{rel}/officeDocument" Target="word/document.xml"/>'
            "</Relationships>",
        )
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{body}</w:body></w:document>",
        )


async def _word_check(session: ClientSession, root: Path) -> None:
    source = root / "report.docx"
    output = root / "new report.docx"
    paragraph = "<w:p><w:r><w:t>April</w:t></w:r></w:p>"
    _word_file(
        source,
        f"{paragraph}<w:tbl><w:tblPr/><w:tblGrid><w:gridCol/></w:tblGrid>"
        f"<w:tr><w:tc>{paragraph}</w:tc></w:tr></w:tbl>",
    )
    original = source.read_bytes()
    page = await session.call_tool("inspect_docx", {"path": source.name, "offset": 1})
    assert not page.isError and page.structuredContent, page
    [cell] = page.structuredContent["paragraphs"]
    assert cell["paragraph"] == 2 and "table 1, row 1, column 1" in cell["place"]
    request = {
        "path": source.name,
        "output": output.name,
        "revision": page.structuredContent["revision"],
        "operations": [{"paragraph": 2, "old_text": cell["text"], "new_text": "May"}],
    }
    result = await session.call_tool("edit_docx", request)
    assert not result.isError and result.structuredContent, result
    report = result.structuredContent
    assert report["source_revision"] == sha256(original).hexdigest()
    assert report["receipt"]["requested"] == ["paragraph 2"]
    assert (await session.call_tool("edit_docx", request)).isError
    assert source.read_bytes() == original
    assert report["revision"] == sha256(output.read_bytes()).hexdigest()
    saved = await session.call_tool("inspect_docx", {"path": report["path"]})
    assert not saved.isError and saved.structuredContent, saved
    assert [p["text"] for p in saved.structuredContent["paragraphs"]] == ["April", "May"]


async def _form_check(session: ClientSession, root: Path) -> None:
    source = root / "form.docx"
    output = root / "completed.docx"
    _word_file(
        source,
        '<w:p><w:r><w:fldChar w:fldCharType="begin"><w:ffData><w:name w:val="Paid"/>'
        "<w:checkBox><w:sizeAuto/></w:checkBox></w:ffData></w:fldChar></w:r>"
        "<w:r><w:instrText>FORMCHECKBOX</w:instrText></w:r>"
        '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>',
    )
    original = source.read_bytes()
    inspected = await session.call_tool("inspect_docx_form", {"path": source.name})
    assert not inspected.isError and inspected.structuredContent, inspected
    (field,) = inspected.structuredContent["fields"]
    assert field["name"] == "Paid" and field["value"] is False
    request = {
        "path": source.name,
        "output": output.name,
        "revision": inspected.structuredContent["revision"],
        "operations": [
            {
                "name": field["name"],
                "place": field["place"],
                "old_value": field["value"],
                "new_value": True,
            }
        ],
    }
    result = await session.call_tool("fill_docx_form", request)
    assert not result.isError and result.structuredContent, result
    report = result.structuredContent
    assert report["receipt"]["requested"] == ["f1 (check box, 'Paid')"]
    assert report["source_revision"] == sha256(original).hexdigest()
    assert report["revision"] == sha256(output.read_bytes()).hexdigest()
    saved = await session.call_tool("inspect_docx_form", {"path": report["path"]})
    assert not saved.isError and saved.structuredContent, saved
    assert saved.structuredContent["fields"][0]["value"] is True
    assert source.read_bytes() == original


async def _excel_check(session: ClientSession, root: Path) -> None:
    from openpyxl import Workbook, load_workbook

    source = root / "budget.xlsx"
    output = root / "new budget.xlsx"
    book = Workbook()
    sheet = book.create_sheet("Sales", 0)
    sheet.append(["East", 10, "=B1*2"])
    sheet.append(["West", 10, 20])
    book.save(source)
    original = source.read_bytes()
    area = {"path": source.name, "sheet": "Sales", "range": "A1:C2"}
    page = await session.call_tool("inspect_xlsx", area)
    assert not page.isError and page.structuredContent, page
    location = page.structuredContent
    cell = location["cells"][1]
    assert cell["address"] == "B1" and cell["value"] == 10 and not cell["reason"]
    assert location["cells"][2]["reason"]
    request = {
        "path": source.name,
        "output": output.name,
        "revision": location["revision"],
        "operations": [
            {
                "sheet": location["sheet"],
                "cell": cell["address"],
                "old_value": cell["value"],
                "new_value": 11,
            },
        ],
    }
    result = await session.call_tool("edit_xlsx", request)
    assert not result.isError and result.structuredContent, result
    report = result.structuredContent
    assert report["source_revision"] == sha256(original).hexdigest()
    assert report["receipt"]["requested"] == ["cell Sales!B1"]
    assert report["receipt"]["allowed_consequences"] == ["recalculated Sales!C1"]
    assert not report["receipt"]["collateral"]
    assert (await session.call_tool("edit_xlsx", request)).isError
    assert source.read_bytes() == original
    assert report["revision"] == sha256(output.read_bytes()).hexdigest()
    saved = await session.call_tool("inspect_xlsx", {**area, "path": report["path"]})
    assert not saved.isError and saved.structuredContent, saved
    assert [c["value"] for c in saved.structuredContent["cells"]] == [
        "East",
        11,
        None,
        "West",
        10,
        20,
    ]
    assert list(load_workbook(output, data_only=True)["Sales"].values) == [
        ("East", 11, 22),
        ("West", 10, 20),
    ]


async def check() -> None:
    assert importlib.util.find_spec("coscribe") is None
    manifest = json.loads((PACKAGE / "server.json").read_text(encoding="utf-8"))
    # The Registry compares the GitHub login case-sensitively, so lowercase is refused.
    assert manifest["name"].startswith("io.github.OICWS/")
    (package,) = manifest["packages"]
    installed = metadata(package["identifier"])
    assert installed["Version"] == package["version"] == manifest["version"]
    marker = rf"mcp-name: {re.escape(manifest['name'])}(?![\w.-])"
    assert re.search(marker, str(installed.get_payload()))
    for engine in (
        "coscribe-dashboard",
        "coscribe-pdf",
        "coscribe-pptx",
        "coscribe-xlsx",
        "coscribe-docx",
    ):
        assert version(engine) == package["version"], engine
        assert f"{engine}=={package['version']}" in installed.get_all("Requires-Dist")
    command = shutil.which("coscribe-mcp")
    assert command is not None, "The standalone package did not install its command"

    with TemporaryDirectory(prefix="coscribe mcp ") as directory:
        shutil.copyfile(FIXTURE, Path(directory) / "review notes.pdf")
        with TestClient(
            authenticated_app(create_server(Path(directory)), "wheel-test"),
            base_url="http://127.0.0.1:8765",
        ) as client:
            response = client.post(
                "/mcp",
                headers={
                    "Authorization": "Bearer wheel-test",
                    "Accept": "application/json, text/event-stream",
                },
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            )
            response.raise_for_status()
            http_tools = {t["name"] for t in response.json()["result"]["tools"]}
            assert "read_sheet" in http_tools
            assert {"inspect_docx", "edit_docx", "inspect_xlsx", "edit_xlsx"}.isdisjoint(http_tools)
            assert {"inspect_docx_form", "fill_docx_form"}.isdisjoint(http_tools)
        parameters = StdioServerParameters(command=command, args=["--root", directory])
        async with (
            stdio_client(parameters) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            assert set(tools) == {
                "list_files",
                "read_pdf",
                "read_sheet",
                "build_deck",
                "check_deck",
                "check_edit",
                "inspect_deck",
                "edit_deck",
                "inspect_docx",
                "edit_docx",
                "inspect_docx_form",
                "fill_docx_form",
                "inspect_xlsx",
                "edit_xlsx",
                "build_dashboard",
                "check_dashboard",
            }, tools
            for document in ("README.md", "CHANGELOG.md"):
                text = (PACKAGE / document).read_text(encoding="utf-8")
                for name, tool in tools.items():
                    summary = (tool.description or "").splitlines()[0].strip()
                    assert any(
                        f"`{name}`" in line and summary in line for line in text.splitlines()
                    ), (document, name, summary)
            listed = await session.call_tool("list_files", {})
            assert not listed.isError and listed.structuredContent == {
                "entries": [{"name": "review notes.pdf", "directory": False}],
                "next_offset": None,
            }, listed
            page = await session.call_tool(
                "read_pdf", {"path": "review notes.pdf", "start_page": 2, "page_count": 1}
            )
            assert not page.isError and page.structuredContent == {
                "pages": [
                    {"page": 2, "text": "Page two", "truncated": False, "cjk_radicals": False}
                ],
            }, page
            await _pdf_check(session, Path(directory))
            await _word_check(session, Path(directory))
            await _form_check(session, Path(directory))
            await _excel_check(session, Path(directory))
            pages = Path(directory) / "slides"
            pages.mkdir()
            (pages / "01.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">'
                '<text x="100" y="120" font-size="32">Quarterly results</text></svg>',
                encoding="utf-8",
            )
            built = await session.call_tool("build_deck", {"pages": "slides", "output": "q1.pptx"})
            assert not built.isError, built
            checked = await session.call_tool("check_deck", {"path": "q1.pptx"})
            for result in (built, checked):
                assert not result.isError and result.structuredContent["ok"], result
                assert result.structuredContent["slides"] == 1
                assert result.structuredContent["path"] == "q1.pptx"
            sample = PACKAGE.parent / "coscribe-dashboard/tests/sample"
            shutil.copytree(sample, Path(directory) / "sales")
            source = {"path": "sales/sales.html"}
            checked = await session.call_tool("check_dashboard", source)
            assert not checked.isError and checked.structuredContent["ok"], checked
            built = await session.call_tool("build_dashboard", {**source, "output": "sales.html"})
            assert not built.isError and built.structuredContent == {
                **checked.structuredContent,
                "path": "sales.html",
            }, built
            assert "window.coscribe=" in Path(directory, "sales.html").read_text(encoding="utf-8")
    print("Read PDF, edited Word and Excel and checked a deck and a Dashboard over stdio.")


if __name__ == "__main__":
    asyncio.run(check())
