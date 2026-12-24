"""A Doc is read by one Markdown parser: what the export, an edit, a rename and a copy each see is
what the editor sees. Every kind of content is tried in every place it can stand in."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from docx import Document
from docx.table import Table
from PIL import Image

from coscribe.tools import doc_body, docx_from_doc
from coscribe.tools._chart_data import parse_chart_table
from coscribe.tools.office.doc import (
    Delete,
    DocAssetRefused,
    Insert,
    Replace,
    add_doc_asset,
    add_doc_comment,
    apply_edits,
    read_doc,
    read_doc_asset,
    read_doc_comments,
    read_doc_file,
)

HEAD = "---\ncoscribe: doc\n---\n\n"
SEPARATORS = ["\u2028", "\u2029", "\x85", "\x0b", "\x0c", "\x1c", "\x1e"]


def _word(body: str) -> Document:
    return Document(io.BytesIO(docx_from_doc(doc_body(HEAD + body))))


def _seen(document: Document) -> list[str]:
    seen: list[str] = []
    for part in document.iter_inner_content():
        if isinstance(part, Table):
            seen += [cell.text for row in part.rows for cell in row.cells]
        else:
            seen.append(part.text)
    return [text for text in seen if text]


CONTENT = {
    "paired parentheses": ("[Entry](https://e.test/a_(b_(2025)))", ["Entry"]),
    "character references": ("R&#38;D &amp; &#163;25, `R&amp;D`", ["R&D & £25, R&amp;D"]),
    "comment marker": (
        "Handoff: {{comment: Finance approves}}",
        ["Handoff: {{comment: Finance approves}}"],
    ),
    "directive": ("[TOC]", ["[TOC]"]),
    "export marker": ('§code:"x"§', ['§code:"x"§']),
    "code": ("```yaml\norders:\n  approved: 10\n```", ["orders:\n  approved: 10"]),
    "code that looks like markdown": ("~~~\n# no\n\n- no\n~~~", ["# no\n\n- no"]),
    "table": (
        "| a | b |\n| --- | --- |\n| -- | --- |\n| c\\|d | **e** |",
        ["a", "b", "--", "---", "c|d", "e"],
    ),
    "row with more cells than its header": (
        "| a | b |\n| --- | --- |\n| c | d | **e** | f\\|g | |\n| h |",
        ["a", "b", "c", "d", "e", "f|g", "h"],
    ),
    "html paragraph": ("<p>Wait for clearance.</p>", ["Wait for clearance."]),
    "html table": ("<table><tr><td>Pallet count 48</td></tr></table>", ["Pallet count 48"]),
    "styles": ("***x*** ~~old~~ **a *b* c**", ["x old a b c"]),
    "picture": ("![R&amp;D *plan*](no.png)", ["[Picture: R&D plan]"]),
    "heading 5": ("##### Deep", ["Deep"]),
}
PLACES = {
    "alone": lambda text: text,
    "in a quote": lambda text: _under(text, "> ", "> "),
    "in a list item": lambda text: "- item\n\n" + _under(text, "  ", "  "),
    "in a numbered quote": lambda text: "1. item\n\n" + _under(text, "   > ", "   > "),
    "in a callout": lambda text: "> [!NOTE]\n>\n" + _under(text, "> ", "> "),
}


def _under(text: str, first: str, rest: str) -> str:
    head, *lines = text.split("\n")
    return "\n".join([first + head, *(rest + line for line in lines)])


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("kind", CONTENT)
def test_word_shows_what_the_doc_says_wherever_it_stands(kind: str, place: str) -> None:
    text, expected = CONTENT[kind]
    seen = _seen(_word(f"Before.\n\n{PLACES[place](text)}\n\nAfter."))

    assert seen[0] == "Before." and seen[-1] == "After."
    assert [line for line in seen[1:-1] if line not in ("item", "NOTE")] == expected


def test_a_link_keeps_its_whole_address_and_its_look() -> None:
    document = _word("See [**the** entry](https://e.test/Dock_(West_(2))) now.")
    (link,) = document.paragraphs[0].hyperlinks
    assert (link.address, link.text) == ("https://e.test/Dock_(West_(2))", "the entry")
    assert [run.bold for run in link.runs] == [True, None]


@pytest.mark.parametrize("before", ["", "- outer\n\n"], ids=["alone", "nested"])
@pytest.mark.parametrize("start", [0, 1, 7])
def test_a_numbered_list_starts_where_it_starts(before: str, start: int) -> None:
    pad = "  " if before else ""
    document = _word(f"{before}{pad}{start}. a\n{pad}{start + 1}. b\n\nText\n\n1. c")
    numbers = [p for p in document.paragraphs if p.text in ("a", "b", "c")]
    root = document.part.numbering_part.element
    starts = []
    for paragraph in numbers:
        num = paragraph._p.pPr.numPr
        abstract = root.num_having_numId(num.numId.val).abstractNumId.val
        starts += root.xpath(
            f"./w:abstractNum[@w:abstractNumId='{abstract}']"
            f"/w:lvl[@w:ilvl='{num.ilvl.val}']/w:start/@w:val"
        )
    assert starts == [str(start), str(start), "1"]
    ids = [p._p.pPr.numPr.numId.val for p in numbers]
    assert ids[0] == ids[1] != ids[2]


@pytest.mark.parametrize(
    ("item", "shown"),
    [
        ("[x] done", "☑ done"),
        ("[ ] **to do**", "☐ to do"),
        ("`[x] code`", "[x] code"),
        ("\\[x] escaped", "[x] escaped"),
        ("**[x] bold**", "[x] bold"),
        ("&#91;x] spelled", "[x] spelled"),
        ("[x](https://e.test) link", "x link"),
    ],
)
def test_only_a_box_written_as_one_is_a_task(item: str, shown: str) -> None:
    (paragraph,) = _word(f"- {item}").paragraphs
    assert paragraph.text == shown


def test_an_item_that_opens_with_code_keeps_its_number() -> None:
    document = _word("1. ```\n   x\n   ```\n2. two")
    assert [(p.style.name, p.text) for p in document.paragraphs] == [
        ("List Number", ""),
        ("Normal", "x"),
        ("List Number", "two"),
    ]


@pytest.mark.parametrize("kind", ["bar", "Bar", "BAR", "line", "LINE", "Pie"])
def test_a_chart_kind_in_any_case_is_a_native_chart_with_its_own_title(kind: str) -> None:
    body = f"```chart\n{kind} Claims §§ 12–14\n| q | n |\n| --- | --- |\n| A | 1,250 |\n```"
    data = docx_from_doc(doc_body(HEAD + body))
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        chart = package.read("word/charts/chart1.xml").decode()
    assert "Claims §§ 12–14" in chart and ">1250" in chart
    assert not Document(io.BytesIO(data)).tables


@pytest.mark.parametrize(
    "number", ["12,5", "1,23,4", "1.234,56", "1,,5", ",5", "12,", "1_000", "nan", "inf", "", "--"]
)
def test_an_unclear_chart_number_is_refused_and_the_word_file_shows_it_as_written(
    number: str,
) -> None:
    table = f"| q | n |\n| --- | --- |\n| A | 3 |\n| B | {number} |"
    with pytest.raises(ValueError, match="not numeric"):
        parse_chart_table(table, "chart")
    document = _word(f"```chart\nbar Weights\n{table}\n```")
    assert _seen(document) == [t for t in ["Weights", "q", "n", "A", "3", "B", number] if t]


@pytest.mark.parametrize(
    ("data", "words"),
    [
        ("", ""),
        ("| q | n |", "q n"),
        ("| q | n |\n| --- | --- |", "q n"),
        ("| only |", "only"),
        ("| q | n |\n| --- | --- |\n| A | 1 | extra |\n| B |", "q n A 1 extra B"),
        ("| q | n |\n| --- | --- |\n| A | 1 |\n| -- | -- |", "q n A 1 -- --"),
        ("q | n\nto be agreed", "q n to be agreed"),
        ("| q | n |\n| --- | --- |\n| A | 1 | note |", "q n A 1 note"),
        ("| q | n | n |\n| --- | --- | --- |\n| A | 1 | 2 |", "q n n A 1 2"),
    ],
)
def test_a_chart_that_cannot_be_drawn_loses_no_word(data: str, words: str) -> None:
    seen = _seen(_word(f"```chart\nbar Forecast\n{data}\n```\n\nAfter."))
    assert " ".join(seen).split() == f"Forecast {words} After.".split()


@pytest.mark.parametrize(
    ("number", "value"),
    [("1,250", 1250), ("12,345,678.5", 12345678.5), ("-3", -3), (".5", 0.5), ("1e3", 1000)],
)
def test_a_plain_chart_number_is_read(number: str, value: float) -> None:
    _, series = parse_chart_table(f"| q | n |\n| --- | --- |\n| A | {number} |", "chart")
    assert series == {"n": [value]}


@pytest.mark.parametrize("separator", SEPARATORS)
def test_a_line_separator_in_the_text_moves_no_block(separator: str) -> None:
    source = f"{HEAD}# Title\n\nSuite{separator}12\n\nBudget is approved.\n\nLast clause.\n"
    doc = read_doc(source)
    assert [b.text for b in doc.blocks] == [
        "# Title",
        f"Suite{separator}12",
        "Budget is approved.",
        "Last clause.",
    ]
    edited = apply_edits(source, [Replace(2, "Budget is approved.", "Budget is open.")])
    assert edited == source.replace("approved", "open")
    words = " ".join(_seen(Document(io.BytesIO(docx_from_doc(doc_body(source))))))
    assert words.split() == "Title Suite 12 Budget is approved. Last clause.".split()


@pytest.mark.parametrize("eol", ["\r\n", "\r"])
def test_a_doc_reads_and_saves_the_same_with_any_line_ending(eol: str) -> None:
    body = (
        "# T\n\nOne\ntwo\n\n```chart\nbar S\n| q | n |\n| -- | -- |\n| A | 3 |\n```\n\n- a\n- b\n"
    )
    source = HEAD + body

    def save(text: str) -> str:
        blocks = read_doc(text).blocks
        return apply_edits(text, [Insert(1, "New\nline"), Delete(3, blocks[3].text)])

    assert save(source.replace("\n", eol)) == save(source).replace("\n", eol)
    assert doc_body(source.replace("\n", eol)) == doc_body(source)


@pytest.mark.parametrize("eol", ["\n", "\r\n", "\r"])
@pytest.mark.parametrize("tail", ["", "{eol}", "{eol}{eol}"])
@pytest.mark.parametrize("mask", range(1, 16))
def test_any_blocks_can_be_deleted_together(mask: int, tail: str, eol: str) -> None:
    texts = ["One", "- two\n- 2", "Three", "Four"]
    source = (HEAD + "\n\n".join(texts)).replace("\n", eol) + tail.format(eol=eol)
    gone = [n for n in range(4) if mask >> n & 1]
    blocks = read_doc(source).blocks
    results = {
        apply_edits(source, [Delete(n, blocks[n].text) for n in order])
        for order in (gone, gone[::-1])
    }
    (result,) = results
    left = [b.text for b in read_doc(result).blocks]
    assert left == [b.text for b in blocks if b.index not in gone]
    assert result.startswith(HEAD.replace("\n", eol))
    if left and tail == "{eol}":
        assert result.endswith(left[-1] + eol)


def test_a_block_can_be_added_where_the_last_two_go() -> None:
    source = HEAD + "One\n\nTwo\n\nThree\n"
    edits = [Delete(1, "Two"), Delete(2, "Three"), Insert(0, "New")]
    assert apply_edits(source, edits) == HEAD + "One\n\nNew\n"


@pytest.mark.parametrize("eol", ["\r\n", "\r"])
def test_a_comment_can_be_made_on_a_wrapped_block(tmp_path: Path, eol: str) -> None:
    path = tmp_path / "plan.md"
    path.write_bytes((HEAD + "One\ntwo\n").replace("\n", eol).encode())
    seen = read_doc_file(path)["blocks"][0]["text"]
    add_doc_comment(path, block=0, text="Why?", author="Reader", sent=False, seen=seen)
    assert read_doc_comments(path)[0]["block"] == 0


@pytest.mark.parametrize("kind", ["PNG", "JPEG", "GIF", "WEBP"])
def test_a_picture_cut_short_is_refused_at_every_length(tmp_path: Path, kind: str) -> None:
    path = tmp_path / "plan.md"
    path.write_text(HEAD)
    frames = [Image.effect_noise((48, 40), 60 + n).convert("RGB") for n in range(2)]
    data = io.BytesIO()
    more = {"save_all": True, "append_images": frames[1:]} if kind in ("GIF", "WEBP") else {}
    frames[0].save(data, kind, **more)
    whole = data.getvalue()
    assert add_doc_asset(path, "a", whole)["width"] == 48
    for part in (0.3, 0.5, 0.7, 0.9, 0.99):
        with pytest.raises(DocAssetRefused) as refused:
            add_doc_asset(path, "a", whole[: int(len(whole) * part)])
        assert refused.value.code == "not_a_picture"
    assert len(list((tmp_path / "plan.doc" / "assets").iterdir())) == 1


@pytest.mark.parametrize("name", ["plan", "a b", "Terms) final", "Harbor%20Desk", "R&D", "预算"])
def test_a_picture_of_a_doc_with_any_name_is_in_the_word_file(tmp_path: Path, name: str) -> None:
    path = tmp_path / f"{name}.md"
    path.write_text(HEAD)
    data = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(data, "PNG")
    src = add_doc_asset(path, "a.png", data.getvalue())["src"]
    path.write_text(f"{HEAD}![Mark](<{src}>)\n", encoding="utf-8")

    def picture(found: str) -> bytes | None:
        asset = read_doc_asset(path, found)
        return asset[0] if asset else None

    document = Document(io.BytesIO(docx_from_doc(doc_body(path, picture=picture))))
    assert len(document.inline_shapes) == 1
