"""EditPdf's running_text: a page-number label rewritten in each page's own content after pages
went in, and a header and label copied onto a page that came from another PDF."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    ContentStream,
    DictionaryObject,
    NameObject,
    NumberObject,
    StreamObject,
)
from reportlab.pdfgen import canvas

from coscribe.tools.office.document_tools import build_document_tools


def _tools(root: Path) -> dict[str, Any]:
    return {tool.__name__: tool for tool in build_document_tools(root)}  # type: ignore[attr-defined]


def _cmap(writer: PdfWriter, ranges: list[tuple[int, int]]) -> Any:
    """A ToUnicode map reading each code in `ranges` as the ASCII character it is."""
    lines = b"".join(b"<%02X> <%02X> <%04X>\n" % (low, high, low) for low, high in ranges)
    stream = StreamObject()
    stream.set_data(
        b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        b"1 begincodespacerange <00> <FF> endcodespacerange\n"
        + b"%d beginbfrange\n" % len(ranges)
        + lines
        + b"endbfrange\nendcmap CMapName currentdict /CMap defineresource pop end end\n"
    )
    return writer._add_object(stream)


def _book(path: Path, pages: int, body: str = "", without: str = "") -> None:
    """A book whose pages carry a "Field Guide" header and a "Page N" footer, its font read
    through a ToUnicode map (as a real PDF maker writes one) that lacks the characters
    `without`; page 1 also holds a second subset of the same font that has them."""
    sheet = canvas.Canvas(str(path), pagesize=(595, 842))
    for number in range(1, pages + 1):
        sheet.setFont("Helvetica", 9)
        sheet.setFillColorRGB(0.4, 0.4, 0.4)
        sheet.drawRightString(551, 806, "Field Guide")
        sheet.drawCentredString(297.5, 30, f"Page {number}")
        sheet.setFillColorRGB(0, 0, 0)
        sheet.drawString(60, 500, body or f"Chapter {number}")
        sheet.showPage()
    sheet.save()
    writer = PdfWriter(clone_from=PdfReader(str(path)))
    gaps = sorted(ord(c) for c in without)
    ranges, low = [], 0x20
    for gap in gaps:
        ranges.append((low, gap - 1))
        low = gap + 1
    ranges.append((low, 0x7E))
    partial = _cmap(writer, ranges)
    # An embedded font lists its widths; Helvetica's digits are 556/1000 em.
    widths = ArrayObject([NumberObject(556)] * (0x7E - 0x20 + 1))
    for page in writer.pages:
        for font in page["/Resources"]["/Font"].values():
            font = font.get_object()
            font[NameObject("/ToUnicode")] = partial
            font[NameObject("/FirstChar")] = NumberObject(0x20)
            font[NameObject("/Widths")] = widths
    if without:
        spare = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
                NameObject("/ToUnicode"): _cmap(writer, [(0x20, 0x7E)]),
            }
        )
        fonts = writer.pages[0]["/Resources"]["/Font"]
        fonts[NameObject("/F9")] = writer._add_object(spare)
    with path.open("wb") as handle:
        writer.write(handle)


def _cover(path: Path, text: str) -> None:
    sheet = canvas.Canvas(str(path), pagesize=(595, 842))
    sheet.drawString(60, 700, text)
    sheet.showPage()
    sheet.save()


def _lines(path: Path) -> list[list[tuple[str, float, float]]]:
    """Each page's pieces of text with where they start (x, y)."""
    pages = []
    for page in PdfReader(str(path)).pages:
        found: list[tuple[str, float, float]] = []

        def keep(text: str, _cm: Any, tm: Any, _font: Any, _size: Any, found: Any = found) -> None:
            if text.strip():
                found.append((text.strip(), round(tm[4], 1), round(tm[5], 1)))

        page.extract_text(visitor_text=keep)
        pages.append(found)
    return pages


def test_labels_take_their_new_numbers_and_an_inserted_page_gets_the_header_and_label(
    tmp_path: Path,
):
    _book(tmp_path / "book.pdf", 3)
    _cover(tmp_path / "toc.pdf", "Contents")

    report = _tools(tmp_path)["EditPdf"](
        path="book.pdf",
        ops=[
            {"op": "insert", "from": "toc.pdf", "at": 2},
            {"op": "running_text", "text": "Page {n}"},
            {"op": "running_text", "text": "Field Guide"},
        ],
    )

    pages = _lines(tmp_path / "book.pdf")
    footers = [[t for t, _, y in page if y < 100] for page in pages]
    assert footers == [["Page 1"], ["Page 2"], ["Page 3"], ["Page 4"]]
    assert [t for t, _, y in pages[1] if y > 800] == ["Field Guide"]
    assert [t for t, _, _ in pages[1] if t == "Contents"] == ["Contents"]
    # The copy sits where the other pages draw it.
    assert {(x, y) for page in pages for t, x, y in page if t == "Field Guide"} == {
        (pages[0][0][1], pages[0][0][2])
    }
    numbers, header = report["running_text"]
    # Page 2's copy came from page 3 still reading "Page 2", so it needed no new number.
    assert numbers["copied_to"] == [2] and numbers["changed"] == [3, 4]
    assert header["copied_to"] == [2] and header["not_changed"] == {}


def test_a_wider_number_keeps_the_label_centred(tmp_path: Path):
    _book(tmp_path / "book.pdf", 9)
    _cover(tmp_path / "toc.pdf", "Contents")

    _tools(tmp_path)["EditPdf"](
        path="book.pdf",
        ops=[
            {"op": "insert", "from": "toc.pdf", "at": 2},
            {"op": "running_text", "text": "Page {n}"},
        ],
    )

    pages = _lines(tmp_path / "book.pdf")
    [(text, x, _)] = [piece for piece in pages[9] if piece[2] < 100]
    [(_, nine_x, _)] = [piece for piece in pages[8] if piece[2] < 100]
    assert text == "Page 10"
    # Helvetica's digits are 556/1000 em wide: one more digit at 9 pt starts 2.5 pt further left.
    assert abs((nine_x - x) - 0.556 * 9 / 2) < 0.05


def test_the_label_in_the_footer_changes_and_the_same_words_in_the_body_do_not(tmp_path: Path):
    _book(tmp_path / "book.pdf", 2, body="see Page 1")
    _cover(tmp_path / "toc.pdf", "Contents")

    _tools(tmp_path)["EditPdf"](
        path="book.pdf",
        ops=[
            {"op": "insert", "from": "toc.pdf", "at": 1},
            {"op": "running_text", "text": "Page {n}", "pages": "2-3"},
        ],
    )

    pages = _lines(tmp_path / "book.pdf")
    assert [t for t, _, y in pages[1] if y < 100] == ["Page 2"]
    assert [t for t, _, y in pages[1] if y == 500] == ["see Page 1"]
    assert [t for t, _, y in pages[0] if y < 100] == []  # page 1 was not chosen


def test_a_digit_missing_from_the_pages_subset_comes_from_another_subset_of_the_font(
    tmp_path: Path,
):
    _book(tmp_path / "book.pdf", 6, without="7")
    _cover(tmp_path / "toc.pdf", "Contents")

    report = _tools(tmp_path)["EditPdf"](
        path="book.pdf",
        ops=[
            {"op": "insert", "from": "toc.pdf", "at": 2},
            {"op": "running_text", "text": "Page {n}"},
        ],
    )

    pages = _lines(tmp_path / "book.pdf")
    assert "".join(t for t, _, y in pages[6] if y < 100).replace(" ", "") == "Page7"
    assert report["running_text"][0]["not_changed"] == {}


def test_text_no_page_draws_is_reported_not_invented(tmp_path: Path):
    _book(tmp_path / "book.pdf", 2)

    report = _tools(tmp_path)["EditPdf"](
        path="book.pdf", ops=[{"op": "running_text", "text": "第 {n} 页"}]
    )

    assert report["running_text"][0]["not_changed"] == {"all": "no page draws this text"}
    assert [[t for t, _, y in page if y < 100] for page in _lines(tmp_path / "book.pdf")] == [
        ["Page 1"],
        ["Page 2"],
    ]


def test_pages_that_went_in_renumber_the_labels_unless_the_op_keeps_them(tmp_path: Path):
    _book(tmp_path / "book.pdf", 3)
    _cover(tmp_path / "toc.pdf", "Contents")
    tools = _tools(tmp_path)
    insert = {"op": "insert", "from": "toc.pdf", "at": 2}

    renumbered = tools["EditPdf"](path="book.pdf", ops=[insert], save_as="a.pdf")
    kept = tools["EditPdf"](path="book.pdf", ops=[{**insert, "renumber": False}], save_as="b.pdf")

    def footers(name: str) -> list[list[str]]:
        return [[t for t, _, y in page if y < 100] for page in _lines(tmp_path / name)]

    assert footers("a.pdf") == [["Page 1"], ["Page 2"], ["Page 3"], ["Page 4"]]
    assert renumbered["running_text"][0]["changed"] == [3, 4]
    assert footers("b.pdf") == [["Page 1"], [], ["Page 2"], ["Page 3"]]
    assert "running_text" not in kept and "note" not in renumbered


def test_a_page_of_the_file_without_the_label_stays_without_it(tmp_path: Path):
    sheet = canvas.Canvas(str(tmp_path / "book.pdf"), pagesize=(595, 842))
    for number in range(1, 5):
        sheet.setFont("Helvetica", 9)
        if number > 1:
            sheet.drawCentredString(297.5, 30, f"Page {number}")
        sheet.drawString(60, 500, "Cover" if number == 1 else f"Chapter {number}")
        sheet.showPage()
    sheet.save()
    _cover(tmp_path / "toc.pdf", "Contents")

    _tools(tmp_path)["EditPdf"](path="book.pdf", ops=[{"op": "insert", "from": "toc.pdf", "at": 2}])

    footers = [[t for t, _, y in page if y < 100] for page in _lines(tmp_path / "book.pdf")]
    assert footers == [[], ["Page 2"], ["Page 3"], ["Page 4"], ["Page 5"]]


def _contents(path: Path, numbers: list[int]) -> None:
    sheet = canvas.Canvas(str(path), pagesize=(595, 842))
    for line, number in enumerate(numbers):
        sheet.drawString(60, 700 - 20 * line, f"Chapter {number} .......... {number}")
    sheet.showPage()
    sheet.save()


def test_a_contents_page_still_listing_the_old_numbers_is_named(tmp_path: Path):
    _book(tmp_path / "book.pdf", 4)
    _contents(tmp_path / "old.pdf", [2, 3, 4])
    _contents(tmp_path / "new.pdf", [3, 4, 5])
    tools = _tools(tmp_path)

    stale = tools["EditPdf"](
        path="book.pdf", ops=[{"op": "insert", "from": "old.pdf", "at": 2}], save_as="a.pdf"
    )
    fresh = tools["EditPdf"](
        path="book.pdf", ops=[{"op": "insert", "from": "new.pdf", "at": 2}], save_as="b.pdf"
    )

    assert "Page 2, which went in, lists entries at page 2" in stale["note"]
    assert "1 later" in stale["note"]
    assert "note" not in fresh


def _raw_pages(path: Path, streams: list[bytes], indirect_fonts: bool = False) -> None:
    """Pages drawn by the given content streams in the standard Helvetica, named /F1 with no
    ToUnicode map and no widths, as a plain PDF maker writes it."""
    writer = PdfWriter()
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
                NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
            }
        )
    )
    for data in streams:
        page = writer.add_blank_page(595, 842)
        fonts: Any = DictionaryObject({NameObject("/F1"): font})
        if indirect_fonts:
            fonts = writer._add_object(fonts)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
        stream = StreamObject()
        stream.set_data(data)
        page[NameObject("/Contents")] = writer._add_object(stream)
    with path.open("wb") as handle:
        writer.write(handle)


def _renumber(tmp_path: Path, streams: list[bytes], **op: Any) -> list[Any]:
    _raw_pages(tmp_path / "raw.pdf", streams)
    _tools(tmp_path)["EditPdf"](
        path="raw.pdf", ops=[{"op": "running_text", "text": "Page {n}", **op}]
    )
    return _lines(tmp_path / "raw.pdf")


def test_a_plain_standard_font_without_a_unicode_map_is_read_and_renumbered(tmp_path: Path):
    pages = _renumber(tmp_path, [b"BT /F1 9 Tf 280 30 Td (Page 1) Tj ET"], first=9)

    assert [t for t, _, _ in pages[0]] == ["Page 9"]


def test_text_placed_after_the_label_from_its_line_start_stays_put(tmp_path: Path):
    before = b"BT /F1 9 Tf 100 30 Td (Page 9) Tj 0 100 Td (Body) Tj ET"
    pages = _renumber(tmp_path, [before], first=10)

    assert [(t, x) for t, x, _ in pages[0]] == [
        ("Page 10", round(100 - 0.556 * 9 / 2, 1)),
        ("Body", 100),
    ]


def test_spacing_inside_a_tj_array_survives_the_new_number(tmp_path: Path):
    pages = _renumber(
        tmp_path, [b"BT /F1 9 Tf 100 30 Td [(Page) -500 (9) 0 ( end)] TJ ET"], first=7
    )

    content = PdfReader(str(tmp_path / "raw.pdf")).pages[0].get_contents()
    assert content is not None and b"-500" in content.get_data()
    assert "".join(t for t, _, _ in pages[0]).replace(" ", "") == "Page7end"


def test_a_rotated_label_stays_centred_along_its_own_baseline(tmp_path: Path):
    pages = _renumber(tmp_path, [b"BT /F1 9 Tf 0 1 -1 0 100 30 Tm (Page 9) Tj ET"], first=10)

    [(text, x, y)] = pages[0]
    assert text == "Page 10" and x == 100
    assert abs((30 - y) - 0.556 * 9 / 2) < 0.05


def test_a_copy_reads_its_source_before_the_source_is_renumbered(tmp_path: Path):
    _raw_pages(
        tmp_path / "raw.pdf", [b"BT /F1 9 Tf 280 30 Td (Page 1) Tj ET", b""], indirect_fonts=True
    )

    report = _tools(tmp_path)["EditPdf"](
        path="raw.pdf", ops=[{"op": "running_text", "text": "Page {n}", "first": 10}]
    )

    assert report["running_text"][0]["copied_to"] == [2]
    assert report["running_text"][0]["not_changed"] == {}
    assert [[t for t, _, _ in page] for page in _lines(tmp_path / "raw.pdf")] == [
        ["Page 10"],
        ["Page 11"],
    ]


def test_a_font_set_inside_q_is_gone_after_q_and_the_label_is_read_in_its_own(tmp_path: Path):
    stream = b"BT /F1 9 Tf ET q BT /F2 9 Tf ET Q BT 280 30 Td (Page 9) Tj ET"
    _raw_pages(tmp_path / "raw.pdf", [stream])
    writer = PdfWriter(clone_from=PdfReader(str(tmp_path / "raw.pdf")))
    letters = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Courier"),
            NameObject("/Encoding"): DictionaryObject(
                {
                    NameObject("/Differences"): ArrayObject(
                        [NumberObject(48), *(NameObject(f"/{c}") for c in "ABCDEFGHIJ")]
                    )
                }
            ),
        }
    )
    writer.pages[0]["/Resources"]["/Font"][NameObject("/F2")] = writer._add_object(letters)
    with (tmp_path / "raw.pdf").open("wb") as handle:
        writer.write(handle)

    _tools(tmp_path)["EditPdf"](
        path="raw.pdf", ops=[{"op": "running_text", "text": "Page {n}", "first": 10}]
    )

    assert [t for t, _, _ in _lines(tmp_path / "raw.pdf")[0]] == ["Page 10"]


def test_a_label_in_relative_pieces_moves_as_one(tmp_path: Path):
    pages = _renumber(tmp_path, [b"BT /F1 9 Tf 100 30 Td (Page ) Tj 25 0 Td (9) Tj ET"], first=10)

    assert [(t, x) for t, x, _ in pages[0]] == [("Page 10", round(100 - 0.556 * 9 / 2, 1))]
    content = PdfReader(str(tmp_path / "raw.pdf")).pages[0].get_contents()
    assert content is not None and b"25 0 Td" in content.get_data()  # it follows its prefix


def test_a_horizontally_squeezed_label_moves_by_its_squeezed_width(tmp_path: Path):
    pages = _renumber(tmp_path, [b"BT /F1 9 Tf 50 Tz 100 30 Td (Page 9) Tj ET"], first=10)

    [(text, x, _)] = pages[0]
    assert text == "Page 10"
    assert abs((100 - x) - 0.556 * 9 * 0.5 / 2) < 0.05


def test_text_drawn_in_the_same_op_before_the_label_keeps_its_place(tmp_path: Path):
    stream = b"BT /F1 9 Tf 100 30 Td [(Confidential) -2000 (Page 9)] TJ ET"
    pages = _renumber(tmp_path, [stream], first=10)

    assert [(t, x) for t, x, _ in pages[0]] == [("Confidential Page 10", 100)]


def test_a_font_whose_widths_are_an_indirect_array_is_read(tmp_path: Path):
    _raw_pages(tmp_path / "raw.pdf", [b"BT /F1 9 Tf 100 30 Td (Page 1) Tj ET"])
    writer = PdfWriter(clone_from=PdfReader(str(tmp_path / "raw.pdf")))
    font = writer.pages[0]["/Resources"]["/Font"]["/F1"].get_object()
    font[NameObject("/FirstChar")] = NumberObject(0x20)
    font[NameObject("/Widths")] = writer._add_object(ArrayObject([NumberObject(556)] * 95))
    with (tmp_path / "raw.pdf").open("wb") as handle:
        writer.write(handle)

    _tools(tmp_path)["EditPdf"](
        path="raw.pdf", ops=[{"op": "running_text", "text": "Page {n}", "first": 10}]
    )

    assert [t for t, _, _ in _lines(tmp_path / "raw.pdf")[0]] == ["Page 10"]


def test_a_page_that_names_the_label_only_in_its_body_gets_the_footer(tmp_path: Path):
    footer = b"BT /F1 9 Tf 280 30 Td (Page 1) Tj ET"
    body = b"BT /F1 9 Tf 60 500 Td (See Page 1) Tj ET"
    _raw_pages(tmp_path / "raw.pdf", [footer, body])

    report = _tools(tmp_path)["EditPdf"](
        path="raw.pdf", ops=[{"op": "running_text", "text": "Page {n}"}]
    )

    assert report["running_text"][0]["copied_to"] == [2]
    assert sorted(t for t, _, _ in _lines(tmp_path / "raw.pdf")[1]) == ["Page 2", "See Page 1"]


def test_a_label_drawn_with_other_text_is_not_copied_with_it(tmp_path: Path):
    shared = b"BT /F1 9 Tf 100 30 Td [(Confidential) -2000 (Page 1)] TJ ET"
    _raw_pages(tmp_path / "raw.pdf", [shared, b""])

    report = _tools(tmp_path)["EditPdf"](
        path="raw.pdf", ops=[{"op": "running_text", "text": "Page {n}"}]
    )

    assert report["running_text"][0]["copied_to"] == []
    assert report["running_text"][0]["not_changed"] == {
        2: "page 1 draws it in one piece with other text"
    }
    assert _lines(tmp_path / "raw.pdf")[1] == []


def test_a_copied_label_keeps_the_colour_last_set_before_it(tmp_path: Path):
    footer = b"0 g 1 0 0 rg 0.4 g BT /F1 9 Tf 280 30 Td (Page 1) Tj ET"
    _raw_pages(tmp_path / "raw.pdf", [footer, b""])

    _tools(tmp_path)["EditPdf"](path="raw.pdf", ops=[{"op": "running_text", "text": "Page {n}"}])

    reader = PdfReader(str(tmp_path / "raw.pdf"))
    ops = ContentStream(reader.pages[1].get_contents(), reader).operations
    colours = [name for _, name in ops if name in (b"g", b"rg")]
    assert colours[-1] == b"g"  # the gray set last is in force, not the red before it


def test_text_shown_straight_on_from_the_label_keeps_its_place(tmp_path: Path):
    stream = b"BT /F1 9 Tf 100 30 Td (Page 9) Tj ( | Confidential) Tj ET"
    pages = _renumber(tmp_path, [stream], first=10)

    reader = PdfReader(str(tmp_path / "raw.pdf"))
    ops = ContentStream(reader.pages[0].get_contents(), reader).operations
    assert "".join(t for t, _, _ in pages[0]).replace(" ", "") == "Page10|Confidential"
    # The pull back after the number is the width it gained less the half the label moved left.
    [pull] = [operands[0][0] for operands, name in ops if name == b"TJ" and len(operands[0]) == 1]
    assert abs(float(pull) - 556 / 2) < 0.5


def test_a_ligature_in_the_body_does_not_throw_the_label_off(tmp_path: Path):
    body = b"BT /F1 9 Tf 60 500 Td (\x01nd) Tj ET BT /F1 9 Tf 280 30 Td (Page 1) Tj ET"
    _raw_pages(tmp_path / "raw.pdf", [body])
    writer = PdfWriter(clone_from=PdfReader(str(tmp_path / "raw.pdf")))
    cmap = StreamObject()
    cmap.set_data(
        b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        b"1 begincodespacerange <00> <FF> endcodespacerange\n"
        b"1 beginbfchar\n<01> <00660069>\nendbfchar\n"
        b"1 beginbfrange\n<20> <7E> <0020>\nendbfrange\n"
        b"endcmap CMapName currentdict /CMap defineresource pop end end\n"
    )
    font = writer.pages[0]["/Resources"]["/Font"]["/F1"].get_object()
    font[NameObject("/ToUnicode")] = writer._add_object(cmap)
    with (tmp_path / "raw.pdf").open("wb") as handle:
        writer.write(handle)

    _tools(tmp_path)["EditPdf"](
        path="raw.pdf", ops=[{"op": "running_text", "text": "Page {n}", "first": 7}]
    )

    assert [t for t, _, y in _lines(tmp_path / "raw.pdf")[0] if y < 100] == ["Page 7"]


def test_text_after_the_number_in_the_same_op_keeps_its_place(tmp_path: Path):
    pages = _renumber(tmp_path, [b"BT /F1 9 Tf 100 30 Td (Page 9 | Confidential) Tj ET"], first=10)

    reader = PdfReader(str(tmp_path / "raw.pdf"))
    ops = ContentStream(reader.pages[0].get_contents(), reader).operations
    assert "".join(t for t, _, _ in pages[0]).replace(" ", "") == "Page10|Confidential"
    [suffix] = [operands[0] for operands, name in ops if name == b"TJ"]
    assert abs(float(suffix[0]) - 556 / 2) < 0.5 and str(suffix[1]) == " | Confidential"


def test_a_label_whose_pieces_are_not_all_in_the_margin_is_not_taken(tmp_path: Path):
    split = b"BT /F1 9 Tf 280 30 Td (Page ) Tj ET BT /F1 9 Tf 60 500 Td (9) Tj ET"
    _raw_pages(tmp_path / "raw.pdf", [split])

    report = _tools(tmp_path)["EditPdf"](
        path="raw.pdf", ops=[{"op": "running_text", "text": "Page {n}", "first": 4}]
    )

    assert report["running_text"][0]["not_changed"] == {"all": "no page draws this text"}


def test_a_copied_label_undoes_a_state_set_inside_a_saved_scope_as_its_source_does(
    tmp_path: Path,
):
    scoped = b"BT /F1 9 Tf q /F1 20 Tf Q 280 30 Td (Page 1) Tj ET"
    _raw_pages(tmp_path / "raw.pdf", [scoped, b""])

    report = _tools(tmp_path)["EditPdf"](
        path="raw.pdf", ops=[{"op": "running_text", "text": "Page {n}"}]
    )

    assert report["running_text"][0]["copied_to"] == [2]
    reader = PdfReader(str(tmp_path / "raw.pdf"))
    ops = ContentStream(reader.pages[1].get_contents(), reader).operations
    shown = next(i for i, (_, name) in enumerate(ops) if name == b"Tj")
    [size] = [float(o[1]) for o, name in ops[:shown] if name == b"Tf"][-1:]
    assert size == 9


def test_words_after_the_number_that_belong_to_the_label_move_with_it(tmp_path: Path):
    _raw_pages(tmp_path / "raw.pdf", [b"BT /F1 9 Tf 100 30 Td (Page 9 of 20) Tj ET"])

    _tools(tmp_path)["EditPdf"](
        path="raw.pdf", ops=[{"op": "running_text", "text": "Page {n} of 20", "first": 10}]
    )

    reader = PdfReader(str(tmp_path / "raw.pdf"))
    ops = ContentStream(reader.pages[0].get_contents(), reader).operations
    [(text, x, _)] = _lines(tmp_path / "raw.pdf")[0]
    assert text == "Page 10 of 20" and x == round(100 - 0.556 * 9 / 2, 1)
    [suffix] = [operands[0] for operands, name in ops if name == b"TJ"]
    assert [str(item) for item in suffix] == [" of 20"]  # no pull inside the label


def test_a_copied_label_keeps_every_graphics_state_set_before_it(tmp_path: Path):
    footer = b"/A1 gs /B1 gs BT /F1 9 Tf 280 30 Td (Page 1) Tj ET"
    _raw_pages(tmp_path / "raw.pdf", [footer, b""])
    writer = PdfWriter(clone_from=PdfReader(str(tmp_path / "raw.pdf")))
    states = DictionaryObject(
        {
            NameObject("/A1"): DictionaryObject({NameObject("/ca"): NumberObject(0)}),
            NameObject("/B1"): DictionaryObject({NameObject("/BM"): NameObject("/Multiply")}),
        }
    )
    writer.pages[0]["/Resources"][NameObject("/ExtGState")] = states
    with (tmp_path / "raw.pdf").open("wb") as handle:
        writer.write(handle)

    _tools(tmp_path)["EditPdf"](path="raw.pdf", ops=[{"op": "running_text", "text": "Page {n}"}])

    reader = PdfReader(str(tmp_path / "raw.pdf"))
    ops = ContentStream(reader.pages[1].get_contents(), reader).operations
    assert [str(o[0]) for o, name in ops if name == b"gs"] == ["/A1", "/B1"]


def test_a_page_named_twice_is_renumbered_once(tmp_path: Path):
    pages = _renumber(tmp_path, [b"BT /F1 9 Tf 280 30 Td (Page 9) Tj ET"], first=10, pages="1,1")

    assert [t for t, _, _ in pages[0]] == ["Page 10"]


def test_a_label_placed_by_a_next_line_move_stays_centred(tmp_path: Path):
    stream = b"BT /F1 9 Tf 100 50 Td 20 TL T* (Page 9) Tj ET"
    pages = _renumber(tmp_path, [stream], first=10)

    [(text, x, y)] = pages[0]
    assert text == "Page 10" and y == 30
    assert abs((100 - x) - 0.556 * 9 / 2) < 0.05


def test_copy_header_uses_original_pages_and_skips_the_cover(tmp_path: Path):
    _book(tmp_path / "book.pdf", 3)
    _cover(tmp_path / "cover.pdf", "Cover")
    _tools(tmp_path)["EditPdf"](
        path="book.pdf", ops=[{"op": "insert", "from": "cover.pdf", "at": 1, "renumber": False}]
    )
    _cover(tmp_path / "insert.pdf", "Contents")
    report = _tools(tmp_path)["EditPdf"](
        path="book.pdf",
        ops=[
            {"op": "insert", "from": "insert.pdf", "at": 2},
            {"op": "insert", "from": "insert.pdf", "at": 4},
            {"op": "copy_header"},
        ],
    )

    pages = _lines(tmp_path / "book.pdf")
    headers = [[line for line in page if line[2] > 800] for page in pages]
    assert headers[0] == []
    assert [word for word, _, _ in headers[2]] == ["Field Guide"]
    assert headers[1] == headers[3] == headers[2]
    assert report["running_text"][-1]["copied_to"] == [2, 4]
    for i in (1, 3):
        assert [word for word, _, y in pages[i] if 100 < y < 800] == ["Contents"]


def test_copy_header_without_a_header_leaves_the_insert_alone(tmp_path: Path):
    sheet = canvas.Canvas(str(tmp_path / "book.pdf"), pagesize=(595, 842))
    for chapter in ("A", "B", "C"):
        sheet.drawString(60, 806, chapter)
        sheet.drawString(60, 500, "Shared body")
        sheet.drawString(60, 30, "Shared footer")
        sheet.showPage()
    sheet.save()
    _cover(tmp_path / "insert.pdf", "Contents")
    edit = _tools(tmp_path)["EditPdf"]
    insert = {"op": "insert", "from": "insert.pdf", "at": 2}
    edit(path="book.pdf", ops=[insert], save_as="plain.pdf")
    edit(path="book.pdf", ops=[insert, {"op": "copy_header"}], save_as="checked.pdf")
    assert _lines(tmp_path / "checked.pdf") == _lines(tmp_path / "plain.pdf")


def test_a_number_elsewhere_in_the_margins_is_not_the_labels(tmp_path: Path):
    header = b"BT /F1 9 Tf 100 800 Td (Binder Page) Tj ET\n"
    apart = {
        "in the footer": b"BT /F1 9 Tf 100 30 Td (2027) Tj ET",
        "on the next line": b"BT /F1 9 Tf 100 786 Td (2027) Tj ET",
        "at the right": b"BT /F1 9 Tf 400 800 Td (2027) Tj ET",
        "at the left": b"BT /F1 9 Tf 40 800 Td (2027) Tj ET",
    }
    for place, number in apart.items():
        pages = _renumber(tmp_path, [header + number], first=9)
        assert [t for t, _, _ in pages[0]] == ["Binder Page", "2027"], place
    spaced = b"BT /F1 9 Tf 100 800 Td [(Binder Page) -20000 (2027)] TJ ET"
    pages = _renumber(tmp_path, [spaced], first=9)
    assert "2027" in PdfReader(str(tmp_path / "raw.pdf")).pages[0].extract_text()


def test_a_label_in_pieces_on_one_line_is_still_one_label(tmp_path: Path):
    pieces = [
        b"BT /F1 9 Tf 100 30 Td (Page) Tj ( 2) Tj ET",
        b"BT /F1 9 Tf 100 30 Td (Page) Tj 24 0 Td (2) Tj ET",
        b"BT /F1 9 Tf 100 30 Td (Page) Tj ET BT /F1 9 Tf 130 31 Td (2) Tj ET",
        b"q 0 1 -1 0 60 20 cm BT /F1 9 Tf 0 0 Td (Page) Tj ET BT /F1 9 Tf 26 0 Td (2) Tj ET Q",
    ]
    _raw_pages(tmp_path / "raw.pdf", pieces)

    report = _tools(tmp_path)["EditPdf"](
        path="raw.pdf", ops=[{"op": "running_text", "text": "Page {n}", "first": 5}]
    )

    assert report["running_text"][0]["changed"] == [1, 2, 3, 4]


def test_a_header_that_would_lie_outside_a_smaller_page_is_not_copied(tmp_path: Path):
    path = tmp_path / "raw.pdf"

    def copied(
        x: int, y: int, box: tuple[int, int], shown: str = "(Field manual) Tj"
    ) -> dict[str, Any]:
        header = f"BT /F1 9 Tf {x} {y} Td {shown} ET".encode()
        _raw_pages(path, [header, b"BT /F1 9 Tf 40 300 Td (Map) Tj ET"])
        writer = PdfWriter(clone_from=str(path))
        writer.pages[1].mediabox.upper_right = box
        writer.write(path)
        report: dict[str, Any] = _tools(tmp_path)["EditPdf"](
            path="raw.pdf", ops=[{"op": "running_text", "text": "Field manual"}]
        )["running_text"][0]
        text = PdfReader(str(path)).pages[1].extract_text()
        assert ("Field manual" in text) == bool(report["copied_to"])
        return report

    outside = "smaller than page 1, and the copy would lie outside it"
    for case in [(400, 820, (350, 842)), (320, 820, (350, 842)), (40, 820, (595, 792))]:
        report = copied(*case)
        assert not report["copied_to"] and outside in report["not_changed"][2]
    # 530 plus the 52 points Helvetica takes ends at 582.
    for case in [(40, 820, (350, 842)), (500, 820, (900, 900)), (530, 820, (585, 842))]:
        assert copied(*case)["copied_to"] == [2]
    # Moving on after the last letter, or up to the first, draws nothing there.
    for x, shown in [
        (40, "[(Field manual) -50000] TJ"),
        (400, "[40000 (Field manual)] TJ"),
        (40, "24 Tc (Field manual) Tj"),
        (40, "100 Tw (Field manual  ) Tj"),
    ]:
        assert copied(x, 820, (360, 842), shown)["copied_to"] == [2]
    assert copied(40, 820, (360, 842), "300 Tw (Field manual) Tj")["copied_to"] == []


@pytest.mark.parametrize("pieces", ["two ops", "one op"])
def test_copy_header_takes_a_title_and_a_date_at_both_ends_of_a_line(tmp_path: Path, pieces: str):
    line = {
        "two ops": b"BT /F1 9 Tf 40 820 Td (Field manual) Tj 400 0 Td (May 2026) Tj ET",
        "one op": b"BT /F1 9 Tf 40 820 Td [(Field manual) -38000 (May 2026)] TJ ET",
    }[pieces]
    path = tmp_path / "raw.pdf"
    _raw_pages(path, [line + b"\nBT /F1 9 Tf 40 300 Td (Body) Tj ET"] * 2)
    _raw_pages(tmp_path / "map.pdf", [b"BT /F1 9 Tf 40 300 Td (Map) Tj ET"])

    insert = {"op": "insert", "from": "map.pdf", "at": 2}
    report = _tools(tmp_path)["EditPdf"](path="raw.pdf", ops=[insert, {"op": "copy_header"}])

    assert report["running_text"][0]["copied_to"] == [2]
    text = PdfReader(str(path)).pages[1].extract_text()
    assert "Field manual" in text and "May 2026" in text and "Map" in text
