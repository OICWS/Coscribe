"""EditPdf: pages in, out and moved on a PDF the person gave, its properties kept, and CJK text
a PDF maker mapped to radicals made to read back as the characters on the page."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, StreamObject
from reportlab.pdfgen import canvas

from coscribe.tools.office.document_tools import build_document_tools
from coscribe.tools.office.pdf.edit import repaired_cmap


def _tools(root: Path) -> dict[str, Any]:
    return {tool.__name__: tool for tool in build_document_tools(root)}  # type: ignore[attr-defined]


def _pdf(path: Path, labels: list[str], **properties: str) -> None:
    sheet = canvas.Canvas(str(path))
    for label in labels:
        sheet.drawString(100, 700, label)
        sheet.showPage()
    sheet.setTitle(properties.get("title", ""))
    sheet.setAuthor(properties.get("author", ""))
    sheet.save()


def _texts(path: Path) -> list[str]:
    return [page.extract_text().strip() for page in PdfReader(str(path)).pages]


def test_pages_go_in_out_and_move_and_the_files_properties_stay(tmp_path: Path):
    _pdf(tmp_path / "book.pdf", ["p1", "p2", "p3", "p4"], title="Guide", author="Team")
    _pdf(tmp_path / "toc.pdf", ["contents"])

    report = _tools(tmp_path)["EditPdf"](
        path="book.pdf",
        ops=[
            {"op": "insert", "from": "toc.pdf", "at": 2},
            {"op": "delete", "pages": "4"},
            {"op": "move", "pages": "4", "to": 3},
            {"op": "properties", "subject": "Unit plan"},
        ],
    )

    assert _texts(tmp_path / "book.pdf") == ["p1", "contents", "p4", "p2"]
    assert report["pages"] == 4
    assert report["properties"] == {"title": "Guide", "author": "Team", "subject": "Unit plan"}


def test_properties_the_file_leaves_null_are_not_reported_as_text(tmp_path: Path):
    _pdf(tmp_path / "book.pdf", ["p1", "p2"], title="Guide", author="Team")
    data = (tmp_path / "book.pdf").read_bytes()
    # Same length, so the file's cross-reference offsets still hold.
    for value in (b"(Guide)", b"(Team)", b"(unspecified)"):
        data = data.replace(value, b"null".ljust(len(value)))
    (tmp_path / "book.pdf").write_bytes(data)

    report = _tools(tmp_path)["EditPdf"](path="book.pdf", ops=[{"op": "delete", "pages": "1"}])

    assert report["properties"] == {}


def test_a_wrong_page_or_an_empty_result_is_refused_and_the_file_stays(tmp_path: Path):
    _pdf(tmp_path / "book.pdf", ["p1", "p2"])
    tools = _tools(tmp_path)

    with pytest.raises(ValueError, match=r"ops\[0\] \(delete\): pages '3'"):
        tools["EditPdf"](path="book.pdf", ops=[{"op": "delete", "pages": "3"}])
    with pytest.raises(ValueError, match="every page"):
        tools["EditPdf"](path="book.pdf", ops=[{"op": "delete", "pages": "1-2"}])
    with pytest.raises(ValueError, match="insert, delete, move, properties or running_text"):
        tools["EditPdf"](path="book.pdf", ops=[{"op": "rotate"}])
    assert _texts(tmp_path / "book.pdf") == ["p1", "p2"]


def _radical_pdf(path: Path) -> None:
    """A page whose "AB" maps to the Kangxi radicals ⽬ (U+2F6C) and ⾦ (U+2FA6), as Chrome's PDF
    output does for 目 and 金 set in Noto Sans CJK."""
    _pdf(path, ["AB"])
    writer = PdfWriter(clone_from=PdfReader(str(path)))
    cmap = StreamObject()
    cmap.set_data(
        b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        b"1 begincodespacerange <00> <FF> endcodespacerange\n"
        b"1 beginbfchar\n<41> <2F6C>\nendbfchar\n"
        b"1 beginbfrange\n<42> <42> <2FA6>\nendbfrange\n"
        b"endcmap CMapName currentdict /CMap defineresource pop end end\n"
    )
    for font in writer.pages[0]["/Resources"]["/Font"].values():
        font.get_object()[NameObject("/ToUnicode")] = writer._add_object(cmap)
    with path.open("wb") as handle:
        writer.write(handle)


def test_chinese_text_mapped_to_radicals_is_flagged_on_reading_and_repaired_on_saving(
    tmp_path: Path,
):
    _radical_pdf(tmp_path / "toc.pdf")
    tools = _tools(tmp_path)

    before = tools["ReadPdf"](path="toc.pdf")
    report = tools["EditPdf"](path="toc.pdf", ops=[], save_as="fixed.pdf")
    after = tools["ReadPdf"](path="fixed.pdf")

    assert "⽬⾦" in before and "radicals" in before
    assert report["fonts_whose_text_was_repaired"] == 1
    assert "目金" in after and "radicals" not in after


def test_only_the_characters_side_of_a_cmap_changes():
    cmap = (
        b"2 beginbfchar\n<2F6C> <2F6C>\n<0003> <0020>\nendbfchar\n"
        b"2 beginbfrange\n<2F00> <2F01> <2F6C>\n<0010> <0011> [<2FA6> <0041>]\nendbfrange\n"
    )

    fixed = repaired_cmap(cmap)

    assert b"<2F6C> <76EE>" in fixed  # the glyph code stays, the character becomes 目
    assert b"<0003> <0020>" in fixed
    assert b"<2F00> <2F01> [<76EE> <77DB>]" in fixed  # a run of radicals, spelled out
    assert b"<0010> <0011> [<91D1> <0041>]" in fixed


def test_a_copy_of_a_pdf_in_a_read_only_folder_needs_no_write_access_there(tmp_path: Path):
    shared = tmp_path / "shared"
    shared.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    _pdf(shared / "book.pdf", ["p1", "p2"])
    tools = {
        tool.__name__: tool  # type: ignore[attr-defined]
        for tool in build_document_tools(work, extra_readable=[shared])
    }

    tools["EditPdf"](
        path=str(shared / "book.pdf"), ops=[{"op": "delete", "pages": "2"}], save_as="copy.pdf"
    )

    assert _texts(work / "copy.pdf") == ["p1"]
    assert _texts(shared / "book.pdf") == ["p1", "p2"]
    with pytest.raises(PermissionError):
        tools["EditPdf"](path=str(shared / "book.pdf"), ops=[])


@pytest.mark.parametrize(
    "op", [{"op": "delete", "pages": "2"}, {"op": "insert", "from": "new.pdf", "at": 2}]
)
def test_a_position_from_an_older_pdf_cannot_change_the_cover(tmp_path: Path, op: dict[str, Any]):
    book = tmp_path / "book.pdf"
    _pdf(book, ["cover", "end"])
    _pdf(tmp_path / "new.pdf", ["preface"])
    reader = _tools(tmp_path)
    assert "end" in reader["ReadPdf"](path="book.pdf", start_page=2)
    _tools(tmp_path)["EditPdf"](
        path="book.pdf", ops=[{"op": "insert", "from": "new.pdf", "at": 1}]
    )
    before = book.read_bytes()
    with pytest.raises(ValueError, match="changed.*Read"):
        reader["EditPdf"](path="book.pdf", ops=[op])
    assert book.read_bytes() == before
    assert _texts(book) == ["preface", "cover", "end"]



@pytest.mark.parametrize(
    "ops",
    [[{"op": "properties", "title": "Guide"}], [{"op": "insert", "from": "new.pdf"}], []],
    ids=["properties", "append", "empty"],
)
def test_unpositioned_save_cannot_refresh_a_stale_page_selection(
    tmp_path: Path, ops: list[dict[str, Any]]
) -> None:
    book = tmp_path / "book.pdf"
    _pdf(book, ["cover", "end"])
    _pdf(tmp_path / "new.pdf", ["preface"])
    reader = _tools(tmp_path)
    reader["ReadPdf"](path=book.name)
    _tools(tmp_path)["EditPdf"](path=book.name, ops=[{"op": "insert", "from": "new.pdf", "at": 1}])
    reader["EditPdf"](path=book.name, ops=ops)
    saved = book.read_bytes()
    with pytest.raises(ValueError, match="changed.*Read"):
        reader["EditPdf"](path=book.name, ops=[{"op": "delete", "pages": "2"}])
    assert book.read_bytes() == saved

    reader["ReadPdf"](path=book.name)
    reader["EditPdf"](path=book.name, ops=[{"op": "delete", "pages": "3"}])
    assert _texts(book)[:2] == ["preface", "cover"]
