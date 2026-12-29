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


def _document(
    path: Path, text: str, *, even_headers: str | None = None, properties: str = ""
) -> None:
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    types = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    package_rels = "http://schemas.openxmlformats.org/package/2006/relationships"
    parts = {"document.xml": "document.main"}
    body = f"<w:p>{properties}<w:r><w:t>{text}</w:t></w:r></w:p>"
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


async def test_word_copy_matches_the_engine_and_exposes_a_changed_neighbor(shared: Path) -> None:
    source = shared / "before.docx"
    output = shared / "reports" / "after.docx"
    output.parent.mkdir()
    _document(source, "Draft", even_headers="")
    original = source.read_bytes()
    revision = sha256(original).hexdigest()
    op = coscribe_docx.ParagraphReplacement(1, "Draft", "Final & 已核对")
    expected = coscribe_docx.edit_document(original, revision, [op])
    async with _session(shared) as session:
        page = await session.call_tool("inspect_docx", {"path": source.name, "limit": 1})
        assert not page.isError and page.structuredContent, page
        info = page.structuredContent
        assert info["next_offset"] == 1 and info["revision"] == revision
        [paragraph] = info["paragraphs"]
        assert paragraph == asdict(coscribe_docx.inspect_file(source).paragraphs[0])
        args = {
            "path": source.name,
            "output": "reports/after.docx",
            "revision": info["revision"],
            "operations": [asdict(op)],
        }
        edited = await session.call_tool("edit_docx", args)
        assert not edited.isError and edited.structuredContent == {
            "ok": True,
            "path": "reports/after.docx",
            "source_revision": revision,
            "revision": expected.revision,
            "changed_members": list(expected.changed_members),
            "receipt": expected.receipt,
        }
        assert output.read_bytes() == expected.data
        assert (await session.call_tool("edit_docx", args)).isError
        assert output.read_bytes() == expected.data
        # A correct edit receipt cannot certify another version of the copy.
        tampered = shared / "tampered.docx"
        with ZipFile(output) as before, ZipFile(tampered, "w") as after:
            for name in before.namelist():
                after.writestr(name, before.read(name).replace(b">Second<", b">Wrong<"))
        compared = await session.call_tool(
            "check_edit",
            {
                "before": source.name,
                "after": tampered.name,
                "scope": [{"anchor": "Draft", "field": "text"}],
            },
        )
        assert not compared.isError and compared.structuredContent
        receipt = compared.structuredContent["receipt"]
        assert receipt["after_sha256"] != expected.revision
        assert receipt["requested"] == ["paragraph 1 text"]
        assert receipt["collateral"] == ["paragraph 2"]
    assert source.read_bytes() == original


async def test_form_answers_are_typed_and_bound_to_the_shared_file(shared: Path) -> None:
    source = shared / "form.docx"
    text = (
        '<w:sdt><w:sdtPr><w:alias w:val="Company"/><w:text/></w:sdtPr>'
        "<w:sdtContent><w:r><w:t>Draft</w:t></w:r></w:sdtContent></w:sdt>"
    )
    locked = text.replace("Company", "Total").replace(
        "<w:text/>", '<w:lock w:val="contentLocked"/><w:text/>'
    )
    _document(source, "Keep", properties=text + locked)
    before = source.read_bytes()
    original = sha256(before).hexdigest()
    answer = {"name": "Company", "place": "f1", "old_value": "Draft", "new_value": "Approved"}
    args = {
        "path": source.name,
        "output": "new.docx",
        "revision": original,
        "operations": [answer],
    }
    async with _session(shared) as session:
        for path in ("../form.docx", str(source)):
            assert (await session.call_tool("inspect_docx_form", {"path": path})).isError
        page = await session.call_tool("inspect_docx_form", {"path": source.name, "limit": 1})
        assert page.structuredContent and page.structuredContent["next_offset"] == 1
        assert page.structuredContent["revision"] == original
        more = await session.call_tool("inspect_docx_form", {"path": source.name, "offset": 1})
        assert more.structuredContent and more.structuredContent["fields"][0]["reason"]
        refused = await session.call_tool(
            "fill_docx_form",
            {**args, "operations": [answer, {**answer, "name": "Total", "place": "f2"}]},
        )
        assert (
            refused.isError and "Total" in str(refused.content) and "locked" in str(refused.content)
        )
        for invalid in (
            {"output": "../escape.docx"},
            {"output": source.name},
            {"path": "../form.docx"},
            {"revision": "0" * 64},
            {"operations": []},
            {"operations": [answer] * 101},
            {"operations": [answer, answer]},
            {"operations": [{**answer, "old_value": "wrong"}]},
            {"operations": [{**answer, "new_value": 1}]},
            {"operations": [{**answer, "unlock": True}]},
        ):
            assert (await session.call_tool("fill_docx_form", {**args, **invalid})).isError
        assert not (shared / "new.docx").exists() and not (shared.parent / "escape.docx").exists()
        saved = await session.call_tool("fill_docx_form", args)
        assert not saved.isError and saved.structuredContent, saved
        copy = shared / saved.structuredContent["path"]
        assert sha256(copy.read_bytes()).hexdigest() == saved.structuredContent["revision"]
        assert saved.structuredContent["source_revision"] == original
        assert saved.structuredContent["receipt"]["collateral"] == []
        checked = await session.call_tool("inspect_docx_form", {"path": copy.name})
        assert checked.structuredContent
        assert [f["value"] for f in checked.structuredContent["fields"]] == ["Approved", "Draft"]
        assert source.read_bytes() == before


async def test_word_copy_refuses_invalid_targets_or_paths_before_publication(shared: Path) -> None:
    source = shared / "before.docx"
    _document(source, "Draft")
    original = source.read_bytes()
    (shared.parent / source.name).write_bytes(original)
    op = {"paragraph": 1, "old_text": "Draft", "new_text": "Final"}
    args = {
        "path": source.name,
        "output": "after.docx",
        "revision": sha256(original).hexdigest(),
        "operations": [op],
    }
    async with _session(shared) as session:
        for arguments in (
            {"path": "../before.docx"},
            {"path": source.name, "limit": 101},
            {"path": source.name, "offset": -1},
        ):
            assert (await session.call_tool("inspect_docx", arguments)).isError
        for invalid in (
            {"path": "../before.docx"},
            {"output": "../after.docx"},
            {"output": str(shared / "after.docx")},
            {"output": "after.docm"},
            {"output": source.name},
            {"operations": []},
            {"operations": [op] * 101},
            {"operations": [dict(op, paragraph=True)]},
            {"operations": [dict(op, paragraph=0)]},
            {"operations": [dict(op, name="other")]},
            {"operations": [dict(op, new_text="x" * 32_001)]},
        ):
            denied = await session.call_tool("edit_docx", {**args, **invalid})
            assert denied.isError, denied
        for batch, reason in (
            ([op, op], "Duplicate target"),
            ([op, dict(op, paragraph=2)], "Missing or hidden"),
            ([dict(op, old_text="wrong")], "Original text does not match"),
        ):
            result = await session.call_tool("edit_docx", {**args, "operations": batch})
            assert result.isError and reason in str(result.content), result
        assert source.read_bytes() == original
        _document(source, "Draft", even_headers='<w:documentProtection w:enforcement="1"/>')
        protected = source.read_bytes()
        stale = await session.call_tool("edit_docx", args)
        assert stale.isError and "changed" in str(stale.content)
        args["revision"] = sha256(protected).hexdigest()
        refused = await session.call_tool("edit_docx", args)
        assert refused.isError and "protected" in str(refused.content)
        assert source.read_bytes() == protected
        border = '<w:top w:val="single" w:sz="4" w:color="FF000000"/>'
        _document(source, "Draft", properties=f"<w:pPr><w:pBdr>{border}</w:pBdr></w:pPr>")
        faulty = source.read_bytes()
        args["revision"] = sha256(faulty).hexdigest()
        bad_source = await session.call_tool("edit_docx", args)
        assert bad_source.isError and "original Word file" in str(bad_source.content)
        assert "1 format error" in str(bad_source.content)
        assert "FF000000" not in str(bad_source.content)
        assert source.read_bytes() == faulty
        _document(source, "private text</w:noSuchTag>")
        invalid_data = source.read_bytes()
        args["revision"] = sha256(invalid_data).hexdigest()
        for name, request in (("inspect_docx", {"path": source.name}), ("edit_docx", args)):
            response = await session.call_tool(name, request)
            assert response.isError and "private text" not in str(response.content)
        assert source.read_bytes() == invalid_data
    assert list(shared.iterdir()) == [source]
    assert not (shared.parent / "after.docx").exists()
    assert (shared.parent / source.name).read_bytes() == original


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
