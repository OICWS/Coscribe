"""Compare the same files through the public engines and a local MCP client."""

import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import coscribe_docx
import coscribe_xlsx
import pytest
from coscribe_pptx import verification
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches

pytestmark = pytest.mark.anyio


@pytest.fixture
def shared(tmp_path: Path) -> Path:
    root = tmp_path / "shared"
    root.mkdir()
    return root


@asynccontextmanager
async def _session(shared: Path) -> AsyncIterator[ClientSession]:
    parameters = StdioServerParameters(
        command=sys.executable, args=["-m", "coscribe_mcp.server", "--root", str(shared)]
    )
    async with (
        stdio_client(parameters) as (reader, writer),
        ClientSession(reader, writer) as client,
    ):
        await client.initialize()
        yield client


async def _check(
    session: ClientSession,
    before: Path,
    after: Path,
    scope: list[dict[str, Any]],
    **expected: list[str],
) -> None:
    original, candidate = before.read_bytes(), after.read_bytes()
    result = await session.call_tool(
        "check_edit", {"before": before.name, "after": after.name, "scope": scope}
    )
    assert not result.isError, result
    assert result.structuredContent == {
        "receipt": {
            "version": 1,
            "before_sha256": sha256(original).hexdigest(),
            "after_sha256": sha256(candidate).hexdigest(),
            **expected,
        }
    }
    assert (before.read_bytes(), after.read_bytes()) == (original, candidate)
    assert set(before.parent.iterdir()) == {before, after}


async def test_xlsx_keeps_collateral_and_uncertainty(shared: Path) -> None:
    before, after = shared / "before.xlsx", shared / "after.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "Sales"
    sheet.auto_filter.ref = "A1:C4"
    sheet["B4"] = 7
    sheet["C4"] = "=B4*2"
    book.save(before)
    sheet.auto_filter.ref = None
    sheet["B4"] = 8
    sheet["B4"].number_format = "0.00"
    book.save(after)

    scope = coscribe_xlsx.Scope(coscribe_xlsx.snapshot(before), requested={("Sales", "cell", "B4")})
    report = scope.differences(coscribe_xlsx.snapshot(after))
    assert report.requested and report.unverified
    assert report.collateral == ["filter Sales", "style Sales!B4"]
    async with _session(shared) as session:
        await _check(
            session,
            before,
            after,
            [{"sheet": "Sales", "cell": "B4", "field": "value"}],
            requested=report.requested,
            allowed=report.allowed_consequences,
            collateral=report.collateral,
            unverified=sorted(
                f"{coscribe_xlsx.describe(key)}: {reason}"
                for key, reason in report.unverified.items()
            ),
            unchanged=[],
        )


async def test_pptx_binds_original_shape_fields(shared: Path) -> None:
    before, after = shared / "before.pptx", shared / "after.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    shape = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    shape.text = "Draft"
    deck.save(before)
    shape.text = "Final"
    deck.core_properties.modified = datetime(2024, 1, 1)
    deck.save(after)

    scope: list[dict[str, Any]] = [
        {"slide_id": slide.slide_id, "shape_id": shape.shape_id, "field": field}
        for field in ("text", "width")
    ]
    report = verification.compare(
        before.read_bytes(), after.read_bytes(), [verification.Target(**t) for t in scope]
    )
    assert report.requested and report.unchanged and report.allowed
    async with _session(shared) as session:
        await _check(
            session,
            before,
            after,
            scope,
            requested=report.requested,
            allowed=report.allowed,
            collateral=report.collateral,
            unverified=report.unverified,
            unchanged=report.unchanged,
        )


def _document(path: Path, text: str) -> None:
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with ZipFile(path, "w") as package:
        package.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
            'relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        )
        package.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{rel}/officeDocument" Target="word/document.xml"/>'
            "</Relationships>",
        )
        package.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>",
        )


async def test_docx_anchor_and_empty_scope(shared: Path) -> None:
    before, after = shared / "before.docx", shared / "after.docx"
    _document(before, "Draft")
    _document(after, "Final")
    original, candidate = before.read_bytes(), after.read_bytes()
    target = {"anchor": "Draft", "field": "text"}
    report = coscribe_docx.compare(original, candidate, [coscribe_docx.Target(**target)])
    assert report.requested
    async with _session(shared) as session:
        await _check(session, before, after, [target], **asdict(report))
        preserved = coscribe_docx.compare(original, candidate)
        assert preserved.collateral and not preserved.requested
        await _check(session, before, after, [], **asdict(preserved))

        _document(shared.parent / "outside.docx", "Outside")
        for key in ("before", "after"):
            args = {"before": before.name, "after": after.name, "scope": [], key: "../outside.docx"}
            assert (await session.call_tool("check_edit", args)).isError
