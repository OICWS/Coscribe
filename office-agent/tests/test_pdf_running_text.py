"""modify_pdf's running_text: a page-number label rewritten in each page's own content after pages
went in, and a header and label copied onto a page that came from another PDF."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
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

    report = _tools(tmp_path)["modify_pdf"](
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

    _tools(tmp_path)["modify_pdf"](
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

    _tools(tmp_path)["modify_pdf"](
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

    report = _tools(tmp_path)["modify_pdf"](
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

    report = _tools(tmp_path)["modify_pdf"](
        path="book.pdf", ops=[{"op": "running_text", "text": "第 {n} 页"}]
    )

    assert report["running_text"][0]["not_changed"] == {"all": "no page draws this text"}
    assert [[t for t, _, y in page if y < 100] for page in _lines(tmp_path / "book.pdf")] == [
        ["Page 1"],
        ["Page 2"],
    ]


def test_an_insert_that_leaves_the_labels_out_of_order_says_how_to_renumber(tmp_path: Path):
    _book(tmp_path / "book.pdf", 3)
    _cover(tmp_path / "toc.pdf", "Contents")
    tools = _tools(tmp_path)
    insert = {"op": "insert", "from": "toc.pdf", "at": 2}

    told = tools["modify_pdf"](path="book.pdf", ops=[insert], save_as="a.pdf")
    renumbered = tools["modify_pdf"](
        path="book.pdf", ops=[insert, {"op": "running_text", "text": "Page {n}"}], save_as="b.pdf"
    )
    unmoved = tools["modify_pdf"](
        path="book.pdf", ops=[{"op": "properties", "title": "Guide"}], save_as="c.pdf"
    )

    assert '{"op": "running_text", "text": "Page {n}"}' in told["note"]
    assert "note" not in renumbered and "note" not in unmoved
