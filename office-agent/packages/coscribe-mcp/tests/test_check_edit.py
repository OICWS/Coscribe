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


def _document(path: Path, text: str, *, even_headers: str | None = None) -> None:
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    types = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    package_rels = "http://schemas.openxmlformats.org/package/2006/relationships"
    parts = {"document.xml": "document.main"}
    body = f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"
    with ZipFile(path, "w") as package:
        if even_headers is not None:
            parts.update({"options.xml": "settings", "odd.xml": "header", "even.xml": "header"})
            body += (
                '<w:p><w:r><w:br w:type="page"/><w:t>Second</w:t></w:r></w:p>'
                '<w:sectPr><w:headerReference w:type="default" r:id="odd"/>'
                '<w:headerReference w:type="even" r:id="even"/></w:sectPr>'
            )
            package.writestr("word/options.xml", f"<w:settings {ns}>{even_headers}</w:settings>")
            for role in ("odd", "even"):
                package.writestr(
                    f"word/{role}.xml",
                    f"<w:hdr {ns}><w:p><w:r><w:t>{role}</w:t></w:r></w:p></w:hdr>",
                )
            links = "".join(
                f'<Relationship Id="{Path(name).stem}" Type="{rel}/{kind}" Target="{name}"/>'
                for name, kind in parts.items()
                if kind != "document.main"
            )
            package.writestr(
                "word/_rels/document.xml.rels",
                f'<Relationships xmlns="{package_rels}">{links}</Relationships>',
            )
        overrides = "".join(
            f'<Override PartName="/word/{name}" ContentType="{types}.{kind}+xml"/>'
            for name, kind in parts.items()
        )
        package.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
            f'relationships+xml"/>{overrides}</Types>',
        )
        package.writestr(
            "_rels/.rels",
            f'<Relationships xmlns="{package_rels}">'
            f'<Relationship Id="rId1" Type="{rel}/officeDocument" Target="word/document.xml"/>'
            "</Relationships>",
        )
        package.writestr(
            "word/document.xml",
            f'<w:document {ns} xmlns:r="{rel}"><w:body>{body}</w:body></w:document>',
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


async def test_xlsx_local_rate_shadows_workbook_name(shared: Path) -> None:
    from xlsxwriter import Workbook as CachedBook

    def save(path: Path, value: int, local: int = 2, global_: int = 4) -> None:
        with CachedBook(path) as book:
            # Two builds must not differ by the second in which each one ran.
            book.set_properties({"created": datetime(2026, 1, 1)})
            sales = book.add_worksheet("Sales")
            sales.write_column("F2", [2, 3, 5])
            book.define_name("Rate", f"=Sales!$F${global_}")
            book.define_name("Sales!Rate", f"=Sales!$F${local}")
            sales.write("B2", value)
            sales.write_formula("C2", "=B2*Rate", None, 14)
            sales.write_formula("D2", "=100/(B2-8)", None, -100 if value == 7 else "#DIV/0!")

    before, after = shared / "before.xlsx", shared / "after.xlsx"
    save(before, 7)
    async with _session(shared) as session:
        for local, global_, collateral in (
            (2, 4, []),
            (2, 3, ["name Rate"]),
            (3, 4, ["name Sales!Rate"]),
        ):
            save(after, 8, local, global_)
            await _check(
                session,
                before,
                after,
                [{"sheet": "Sales", "cell": "B2", "field": "value"}],
                requested=["cell Sales!B2"],
                allowed=[],
                collateral=collateral,
                unverified=[
                    "Sales!D2 #DIV/0!: new_formula_error",
                    "recalculated Sales!C2: unchecked_cache",
                    "recalculated Sales!D2: unchecked_cache",
                ],
                unchanged=[],
            )


async def test_docx_even_header_switch_changes_page_two(shared: Path) -> None:
    before, after = shared / "before.docx", shared / "after.docx"
    _document(before, "First", even_headers="<w:evenAndOddHeaders/>")
    async with _session(shared) as session:
        for flag, collateral in (
            ('<w:evenAndOddHeaders w:val="1"/>', []),
            ('<w:evenAndOddHeaders w:val="off"/>', ["settings evenAndOddHeaders"]),
            ("", ["settings evenAndOddHeaders"]),
        ):
            _document(after, "First", even_headers=flag)
            await _check(
                session,
                before,
                after,
                [],
                requested=[],
                allowed=[],
                collateral=collateral,
                unverified=[],
                unchanged=[],
            )


async def test_pdf_checks_are_local_bounded_and_read_only(shared: Path) -> None:
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject

    source = shared / "before.pdf"
    target = shared / "after.pdf"
    pdf = PdfWriter()
    pdf.add_blank_page(width=500, height=700)
    pdf.add_blank_page(width=500, height=700)
    pdf.write(source)
    scope = [{"page": 2, "field": "content"}]
    async with _session(shared) as client:
        for index in (1, 0):
            stream = DecodedStreamObject()
            stream.set_data(b"10 10 50 2 re f")
            pdf.pages[index][NameObject("/Contents")] = pdf._add_object(stream)
            pdf.write(target)
            await _check(
                client,
                source,
                target,
                scope,
                requested=["page 2"],
                allowed=[],
                unchanged=[],
                unverified=["page order"] if index == 0 else [],
                collateral=["page 1"] if index == 0 else [],
            )
        # Both blank pages were repainted. Authorizing both still cannot prove their order.
        await _check(
            client,
            source,
            target,
            [{"page": 1, "field": "content"}, *scope],
            requested=["page 1", "page 2"],
            allowed=[],
            unchanged=[],
            unverified=["page order"],
            collateral=[],
        )
        await _check(
            client,
            source,
            target,
            [
                {"page": 2, "field": "annotations"},
                {"outline": 1},
                {"field_name": "recipient"},
                {"property_name": "/Title"},
            ],
            requested=[],
            allowed=[],
            unchanged=["annotations on page 2"],
            unverified=[
                "page order",
                "missing field recipient",
                "missing outline 1",
                "missing property /Title",
            ],
            collateral=["page 1", "page 2"],
        )
        for invalid in ({"page": 0, "field": "content"}, {"anchor": "Hello", "field": "text"}):
            args = {"before": source.name, "after": target.name, "scope": [invalid]}
            assert (await client.call_tool("check_edit", args)).isError
        outside = shared.parent / source.name
        outside.write_bytes(source.read_bytes())
        original = [p.read_bytes() for p in (outside, source, target)]
        for before, after in (("../before.pdf", target.name), (source.name, "../before.pdf")):
            args = {"before": before, "after": after, "scope": scope}
            assert (await client.call_tool("check_edit", args)).isError
        assert [p.read_bytes() for p in (outside, source, target)] == original
