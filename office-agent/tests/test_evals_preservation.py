"""Offline edit-fidelity controls. No model or rendering process required."""

from dataclasses import replace
from pathlib import Path
from zipfile import ZipFile

import pytest

from evals import prices, tasks
from evals.preservation import preservation


def test_all_edit_inputs_match_themselves() -> None:
    for kind, count in (("docx", 4), ("xlsx", 5), ("pptx", 3)):
        edits = [task for task in tasks.discover(kind=kind) if task.expect.original]
        assert len(edits) == count
        for task in edits:
            source = next(p for p in task.inputs if p.name == task.expect.original)
            result = preservation(task, source)["preservation"]
            assert result["score"] == 1 and result["checked"] > 0
            assert preservation(task, None)["preservation"]["score"] == 0


@pytest.mark.parametrize("kind", ["docx", "xlsx", "pptx"])
def test_only_outside_damage_lowers_preservation(tmp_path: Path, kind: str) -> None:
    from docx import Document
    from docx.oxml.ns import qn
    from openpyxl import Workbook
    from pptx import Presentation
    from pptx.util import Inches

    original = tmp_path / f"input.{kind}"
    edited = tmp_path / f"output.{kind}"
    scope = ["Change me"]
    if kind == "docx":
        doc = Document()
        target = doc.add_paragraph("Change me")
        other_paragraph = doc.add_paragraph("Keep me")
        fixed = other_paragraph.runs[0]
        doc.save(original)
        target.text = "Done"
        other_paragraph._p.set(qn("w14:paraId"), "00000017")
        doc.save(edited)
    elif kind == "xlsx":
        scope = ["Sheet!A1"]
        book = Workbook()
        book.active["A1"] = "Change me"
        book.create_sheet("Other")["A1"] = "=1+2"
        book.save(original)
        book.active["A1"] = "Done"
        book.save(edited)
    else:
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        target_box = slide.shapes.add_textbox(0, 0, Inches(2), Inches(1))
        target_box.text = "Change me"
        other = slide.shapes.add_textbox(0, Inches(2), Inches(2), Inches(1))
        other.text = "Keep me"
        deck.save(original)
        target_box.text = "Done"
        deck.save(edited)

    task = tasks.discover(kind=kind)[0]
    expect = replace(task.expect, original=original.name, may_change=scope)
    task = replace(task, expect=expect, inputs=[original], edit_checks=("facts",))
    clean = preservation(task, edited)["preservation"]
    assert clean["score"] == 1 and clean["collateral_changes"] == 0
    if kind == "docx":
        fixed.bold = True
        doc.save(edited)
    elif kind == "xlsx":
        book["Other"]["A1"] = "=2+1"
        book.save(edited)
    else:
        other.left = Inches(1)
        deck.save(edited)
    result = preservation(task, edited)["preservation"]
    assert 0 < result["score"] < 1 and result["changed"]
    assert result["collateral_changes"] == 1


def test_binary_parts_are_byte_exact(tmp_path: Path) -> None:
    task = tasks.discover("03", kind="docx")[0]
    source = next(p for p in task.inputs if p.name == task.expect.original)
    edited = tmp_path / source.name
    with ZipFile(source) as src, ZipFile(edited, "w") as dst:
        for name in src.namelist():
            data = src.read(name)
            dst.writestr(name, data + b" " if name == "customXml/item1.xml" else data)
    assert preservation(task, edited)["preservation"]["changed"] == {"customXml/item1.xml": 1}


def test_go_flash_uses_comparable_token_cost() -> None:
    assert prices.cost(
        "opencode:deepseek-v4.1-flash", 1_000_000, 800_000, 100_000
    ) == pytest.approx(0.0924)
    assert prices.cost("opencode:unknown", 1, 0, 1) is None


def test_width_outside_the_written_range_is_collateral(tmp_path: Path) -> None:
    from openpyxl import Workbook, load_workbook

    task = tasks.discover("05", kind="xlsx")[0]
    original = tmp_path / task.expect.original
    edited = tmp_path / "output.xlsx"
    task = replace(task, inputs=[original], expect=replace(task.expect, may_change=["Budget!D1"]))
    book = Workbook()
    sheet = book.active
    sheet.title = "Budget"
    sheet["A1"] = "Keep me"
    sheet.column_dimensions["A"].width = 14
    book.save(original)
    book = load_workbook(original)
    sheet = book.active
    sheet["D1"] = "Variance"
    sheet.column_dimensions["D"].width = 22
    book.save(edited)
    assert preservation(task, edited)["preservation"]["score"] == 1
    book = load_workbook(edited)
    book.active.column_dimensions["A"].width = 20
    book.save(edited)
    result = preservation(task, edited)["preservation"]
    assert result["score"] < 1 and result["changed"] == {"width Budget!A": 1}


def test_slide_master_is_protected_during_a_text_edit(tmp_path: Path) -> None:
    from pptx import Presentation

    task = tasks.discover("11", kind="pptx")[0]
    original = next(p for p in task.inputs if p.name == task.expect.original)
    edited = tmp_path / "edited.pptx"
    deck = Presentation(original)
    deck.slide_master.name = "Unrequested master"
    deck.save(edited)
    result = preservation(task, edited)["preservation"]
    assert result["changed"]["ppt/slideMasters/slideMaster1.xml"] == 1


def test_local_name_is_protected_even_with_a_workbook_namesake(tmp_path: Path) -> None:
    from openpyxl import Workbook, load_workbook
    from openpyxl.workbook.defined_name import DefinedName

    task = tasks.discover("05", kind="xlsx")[0]
    original = tmp_path / task.expect.original
    edited = tmp_path / "output.xlsx"
    task = replace(task, inputs=[original])
    book = Workbook()
    sheet = book.active
    sheet.title = "Budget"
    book.defined_names.add(DefinedName("Total", attr_text="Budget!$B$1"))
    sheet.defined_names.add(DefinedName("Total", attr_text="Budget!$A$1"))
    book.save(original)

    book = load_workbook(original)
    book.active["D1"] = "Variance"
    book.save(edited)
    assert preservation(task, edited)["preservation"]["collateral_changes"] == 0
    book.active.defined_names["Total"].attr_text = "Budget!$A$2"
    book.save(edited)
    assert preservation(task, edited)["preservation"]["changed"] == {"name Budget!Total": 1}
