"""The list of what a write changed, in the result of the tool or script that wrote the file."""

import json
import time
from io import BytesIO
from itertools import count
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zipfile import ZipFile

import pytest
from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from pptx import Presentation
from pptx.util import Pt

from coscribe.tools import _compare_documents, _what_changed
from coscribe.tools._compare_documents import TooLong, at_most, changed_runs
from coscribe.tools._what_changed import EarlierFiles, after_a_tool, what_changed
from coscribe.tools.exec import scripts

from . import test_edit_check_mutations as mutations
from .web.helpers import _stub_script_env

KINDS = {"docx": "word", "xlsx": "book", "pptx": "deck"}
SLICES = 6


def _saved(document: Any) -> bytes:
    out = BytesIO()
    document.save(out)
    return out.getvalue()


def _book(rows: int = 3) -> Workbook:
    book = Workbook()
    book.active.title = "Costs"
    for row in range(1, rows + 1):
        book.active.append([f"Item {row}", row * 10])
    return book


def _letter(*paragraphs: str) -> bytes:
    document = Document()
    for text in paragraphs:
        document.add_paragraph(text)
    return _saved(document)


def _deck(*titles: str) -> bytes:
    deck = Presentation()
    for title in titles:
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = title
        slide.placeholders[1].text = f"First point of {title}\nSecond point of {title}"
    return _saved(deck)


def _run(root: Path, script: str, write: Any) -> dict[str, Any]:
    before = {p.name: p.read_bytes() for p in root.iterdir()}
    earlier = EarlierFiles(root, script)
    write()
    written = [p.name for p in root.iterdir() if before.get(p.name) != p.read_bytes()]
    return earlier.report({"files_written": sorted(written)})


@pytest.mark.parametrize("fmt", sorted(KINDS))
def test_what_the_engines_report_is_never_left_out(fmt: str) -> None:
    # A sixth of the mutations: one in every kind of part, at a sixth of the time.
    make, check = {
        "docx": (mutations.document, mutations._word_reports),
        "xlsx": (mutations.workbook, mutations._excel_reports),
        "pptx": (mutations.deck, mutations._slides_report),
    }[fmt]
    before = make()
    left_out = []
    for number, (label, after) in enumerate(mutations.package_mutations(before)):
        if number % SLICES:
            continue
        said = what_changed(KINDS[fmt], before, after)
        silent = isinstance(said.get("changes"), str)
        if silent and not mutations._misses(check, before, after):
            left_out.append(label)
    assert left_out == []


def test_no_other_change_hides_behind_new_words() -> None:
    before = mutations.deck()
    deck = Presentation(BytesIO(before))
    deck.slides[0].shapes.title.text_frame.paragraphs[0].runs[0].text = "New title"
    reworded = _saved(deck)
    alone = what_changed("deck", before, reworded)
    assert "everything_else" in alone
    hidden = [
        label
        for number, (label, after) in enumerate(mutations.package_mutations(reworded))
        if number % SLICES == 1
        and not mutations._misses(mutations._slides_report, reworded, after)
        and what_changed("deck", before, after) == alone
    ]
    assert hidden == []


def test_a_script_that_also_drops_a_rule_is_told_so() -> None:
    before = _book()
    before.active.merge_cells("D1:E1")
    before.active["A1"].font = Font(bold=True)
    after = load_workbook(BytesIO(_saved(before)))
    after["Costs"]["B2"] = 99
    after["Costs"].unmerge_cells("D1:E1")
    after["Costs"]["A1"].font = Font()
    said = what_changed("book", _saved(before), _saved(after))
    assert [(c["where"], c["before"], c["after"]) for c in said["changes"]] == [
        ({"sheet": "Costs", "cell": "B2"}, "20", "99")
    ]
    other = " ".join(said["other_changes"])
    assert "merge of Costs!D1:E1" in other and "Costs!A1" in other


def test_an_inserted_paragraph_does_not_shift_the_others() -> None:
    said = what_changed(
        "word", _letter("One", "Two", "Three"), _letter("One", "New", "Two", "Three")
    )
    assert [(c["change"], c["after"]) for c in said["changes"]] == [("added", "New")]
    assert "other_changes" not in said


def test_a_moved_and_reformatted_shape_is_named_with_its_place() -> None:
    before = _deck("Plan", "Risks")
    deck = Presentation(BytesIO(before))
    title = deck.slides[1].shapes.title
    title.left, title.top, title.width, title.height = Pt(10), Pt(20), Pt(300), Pt(50)
    title.text_frame.paragraphs[0].runs[0].font.bold = True
    said = what_changed("deck", before, _saved(deck))
    line = next(line for line in said["other_changes"] if 'slide 2, "Title 1"' in line)
    assert "10 pt" in line and "b=1" not in line
    assert "not bold" in said["changes"][0]["format_was"]


def test_a_long_text_is_shown_from_where_it_differs() -> None:
    start = "word " * 200
    said = what_changed("word", _letter(start + "ten"), _letter(start + "eleven"))
    assert "ten" in said["changes"][0]["before"] and "eleven" in said["changes"][0]["after"]


def test_a_new_sheet_is_listed_with_formulas() -> None:
    before = _book()
    after = load_workbook(BytesIO(_saved(before)))
    sheet = after.create_sheet("Total")
    sheet.append(["Sum", "=SUM(Costs!B1:B3)"])
    said = what_changed("book", _saved(before), _saved(after))
    assert "=SUM(Costs!B1:B3)" in " ".join(said["new_sheets"]["Total"])


def test_the_list_stays_short_and_counts_the_rest() -> None:
    before, after = _book(600), _book(600)
    for row in range(1, 601):
        after.active.cell(row, 1).value = f"Renamed {row} " + "x" * 80
    said = what_changed("book", _saved(before), _saved(after))
    assert len(json.dumps(said)) < 9000
    assert said["changes_not_listed"] + len(said["changes"]) == 600


def test_a_file_that_cannot_be_read_is_named_not_called_clean() -> None:
    before = _letter("One")
    assert what_changed("word", before, before[:200])["not_compared"]
    out = BytesIO()
    with ZipFile(BytesIO(before)) as old, ZipFile(out, "w") as new:
        for name in old.namelist():
            new.writestr(name, b"<broken" if name == "word/document.xml" else old.read(name))
    assert len(what_changed("word", before, out.getvalue())["not_compared"]) == 2


def test_a_script_overwrites_a_file_and_makes_a_copy_of_another(tmp_path: Path) -> None:
    (tmp_path / "letter.docx").write_bytes(_letter("Dear all", "Costs are 5", "Bye", "Sam"))
    (tmp_path / "plan.pptx").write_bytes(_deck("Plan"))

    def write() -> None:
        (tmp_path / "plan.pptx").write_bytes(_deck("New plan"))
        (tmp_path / "final.docx").write_bytes(_letter("Dear all", "Costs are 6", "Bye", "Sam"))
        (tmp_path / "data.csv").write_text("a,b")

    said = _run(tmp_path, "open('letter.docx')", write)
    letter, deck = said["what_changed"]
    assert (letter["file"], letter["compared_with"]) == ("final.docx", "letter.docx")
    assert [c["after"] for c in letter["changes"]] == ["Costs are 6"]
    assert (deck["file"], deck["compared_with"]) == ("plan.pptx", "the version before")
    assert "not asked" not in said["what_changed_note"] and "asked for" in said["what_changed_note"]


def test_an_unrelated_new_file_has_no_list(tmp_path: Path) -> None:
    (tmp_path / "letter.docx").write_bytes(_letter("Dear all", "Bye"))
    said = _run(
        tmp_path, "", lambda: (tmp_path / "other.docx").write_bytes(_letter("Quarterly", "Report"))
    )
    assert "what_changed" not in said


def test_a_file_too_large_to_keep_is_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_what_changed, "_HELD", 10)
    (tmp_path / "letter.docx").write_bytes(_letter("One"))
    said = _run(tmp_path, "", lambda: (tmp_path / "letter.docx").write_bytes(_letter("Two")))
    assert "no copy" in said["what_changed"][0]["not_compared"][0]


def test_a_tool_result_names_the_copy_it_made(tmp_path: Path) -> None:
    path, copy = tmp_path / "a.docx", tmp_path / "a (edited).docx"
    path.write_bytes(_letter("One"))
    copy.write_bytes(_letter("Two"))
    said = after_a_tool({"ok": True}, "a.docx", path.read_bytes(), path, copy)
    entry = said["what_changed"][0]
    assert (entry["file"], entry["compared_with"]) == (copy.name, "a.docx")
    assert after_a_tool({"ok": True}, "a.docx", None, path, path) == {"ok": True}
    assert after_a_tool({"ok": True}, "a.docx", path.read_bytes(), path, path) == {"ok": True}


def test_run_python_lists_a_change_nobody_asked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_script_env(monkeypatch)
    monkeypatch.setattr(scripts, "for_scripts", lambda *a, **kw: None)
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "letter.docx").write_bytes(_letter("Total: 5", "Signed by Sam"))
    run = {t.__name__: t for t in scripts.build_script_tools(root, tmp_path / "state")}["RunPython"]
    result = run(
        script="import docx\nd = docx.Document('letter.docx')\n"
        "d.paragraphs[0].text = 'Total: 6'\nd.paragraphs[1].text = ''\nd.save('letter.docx')",
        description="Update the total",
    )
    assert result["exit_code"] == 0, result
    said = result["what_changed"][0]
    assert {c["before"] for c in said["changes"]} == {"Total: 5", "Signed by Sam"}


def test_a_deck_from_sharepoint_can_be_compared() -> None:
    # SharePoint names its properties' namespace with a bare GUID, which C14N refuses.
    def with_properties(deck: bytes, value: str) -> bytes:
        out = BytesIO(deck)
        with ZipFile(out, "a") as package:
            package.writestr(
                "customXml/item1.xml",
                f'<p xmlns:n="0a5b6c1e-1111-4222-8333-444455556666"><n:a>{value}</n:a></p>',
            )
        return out.getvalue()

    before = with_properties(_deck("Plan"), "x")
    said = what_changed("deck", before, with_properties(_deck("New plan"), "x"))
    assert said["changes"][0]["now"] == "New plan" and "not_compared" not in said
    said = what_changed("deck", before, with_properties(_deck("Plan"), "y"))
    assert "customXml" in " ".join(said["other_changes"])


def test_what_a_reworded_paragraph_lost_beside_its_words_is_named() -> None:
    def letter(words: str, bold: str, broken: bool) -> bytes:
        document = Document()
        paragraph = document.add_paragraph(words)
        paragraph.add_run(bold).bold = True
        paragraph.add_run(" for the whole region")
        if broken:
            paragraph.add_run().add_break(WD_BREAK.PAGE)
        return _saved(document)

    before = letter("The plan is ", "approved", True)
    said = what_changed("word", before, letter("The new plan is ", "approved", False))
    assert len(said["changes"]) == 1 and "lost picture, field, break" in said["other_changes"][0]
    said = what_changed("word", before, letter("The new ", "plan is approved", True))
    assert "on other words" in said["other_changes"][0]
    said = what_changed("word", before, letter("The new plan is ", "approved", True))
    assert "other_changes" not in said


@pytest.mark.parametrize("text", ["", "same"])
def test_thousands_of_equal_paragraphs_do_not_hold_up_the_save(text: str) -> None:
    items = [text] * 20_000
    started = time.perf_counter()
    runs = changed_runs(["first", *items, "last"], ["new", *items, "x", *items[:9000], "end"])
    assert time.perf_counter() - started < 5
    assert runs[0][:1] == (0,) and runs[-1][1::2] == (20_002, 29_003)


def test_a_repeated_block_of_items_is_searched_in_a_bounded_time() -> None:
    items = [str(n) for n in range(200)] * 500
    started = time.perf_counter()
    try:
        with at_most(1):
            changed_runs(items, items[1:] + items[:1])
    except TooLong:
        pass
    assert time.perf_counter() - started < 5


def test_a_link_to_another_folder_is_not_read_for_the_list(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    (tmp_path / "private.docm").write_bytes(_letter("Terms", "Salary 9", "End"))
    try:
        (root / "linked.docm").symlink_to(tmp_path / "private.docm")
    except OSError:
        pytest.skip("this account may not make links")
    new = _letter("Terms", "Salary ?", "End")
    said = _run(root, "linked.docm", lambda: (root / "mine.docm").write_bytes(new))
    assert "what_changed" not in said


def test_a_file_held_by_another_program_after_the_save_is_still_a_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "a.docx"
    path.write_bytes(before := _letter("One"))

    def held(self: Path) -> bytes:
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "read_bytes", held)
    said = after_a_tool({"ok": True}, "a.docx", before, path, path)
    assert said["ok"] and "could not be read" in said["what_changed"][0]["not_compared"][0]


@pytest.mark.parametrize("many", [False, True])
def test_a_comparison_that_takes_too_long_says_so(
    many: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The deadline is tested independently of how busy the Windows runner is.
    clock = count(0.0, _what_changed._SECONDS + 1 if many else 0.0)
    monkeypatch.setattr(_compare_documents, "time", SimpleNamespace(monotonic=clock.__next__))
    order = range(4000) if many else range(1)
    before = _letter(*(f"Item {n}" for n in order))
    after = _letter(*(f"Item {n if n % 2 else 3998 - n}" for n in order), "End")
    started = time.perf_counter()
    said = what_changed("word", before, after)
    assert time.perf_counter() - started < 5
    assert ("takes too long" in " ".join(said.get("not_compared", []))) is many
    if many:
        assert "words and values: comparing these two takes too long" in said["not_compared"]
    else:
        assert "not_compared" not in said and isinstance(said["changes"], list)


def test_nested_content_controls_are_compared_without_growing(tmp_path: Path) -> None:
    def nested(words: str) -> bytes:
        document = Document()
        inner = f"<w:r><w:t>{words}</w:t></w:r>"
        for _ in range(20):
            inner = f"<w:sdt><w:sdtPr/><w:sdtContent>{inner}</w:sdtContent></w:sdt>"
        paragraph = document.add_paragraph()._p
        paragraph.append(parse_xml(f"<w:sdt {nsdecls('w')}>{inner[len('<w:sdt>') :]}"))
        return _saved(document)

    said = what_changed("word", nested("One"), nested("Two"))
    assert "not_compared" not in said and said["changes"][-1]["after"] == "Two"
