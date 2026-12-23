"""Every own edit task tells four answers apart: right, untouched, elsewhere, damaging."""

from __future__ import annotations

import json
import shutil
import warnings
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree as ET
from openpyxl import load_workbook
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.lang import MSO_LANGUAGE_ID
from pptx.enum.text import PP_ALIGN
from pptx.util import Pt

from evals import docx_checks, pptx_checks, tasks, xlsx_checks
from evals.fidelity.delivery import Delivery
from evals.preservation import preservation
from evals.run import check_task
from evals.verdict import split_checks

from .docx_reference import SOLUTIONS as WORD
from .xlsx_reference import SOLUTIONS as EXCEL

EDITS = {
    task.name: task
    for kind in tasks.KINDS
    for task in tasks.discover(kind=kind)
    if task.expect.original
}


def _leaves(slide: Any) -> list[Any]:
    return list(pptx_checks._leaf_shapes(slide.shapes))


def _replace(deck: Any, changes: dict[str, str]) -> None:
    for slide in deck.slides:
        frames = [s.text_frame for s in _leaves(slide) if s.has_text_frame]
        for shape in slide.shapes:
            if shape.has_table:
                frames += [cell.text_frame for row in shape.table.rows for cell in row.cells]
        for run in (r for f in frames for p in f.paragraphs for r in p.runs):
            # Writing a run back, even with its own words, can rewrite its XML.
            for old, new in changes.items():
                if old in run.text:
                    run.text = run.text.replace(old, new)


def _edit_deck(deck: Any) -> None:
    _replace(deck, {"1,280": "1,365", "+8%": "+15%"})
    slide = deck.slides.add_slide(deck.slides[2].slide_layout)
    slide.shapes.title.text = "风险与应对"
    slide.placeholders[1].text = "原材料涨价\n华北大客户订单推迟\n汇率波动"
    order = deck.slides._sldIdLst
    order.insert(3, order[-1])
    theme = next(
        r.target_part for r in deck.slide_master.part.rels.values() if r.reltype.endswith("/theme")
    )
    root = ET.fromstring(theme.blob)
    root.find(".//{*}accent1/{*}srgbClr").set("val", "14532D")
    theme._blob = ET.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _edit_built(deck: Any) -> None:
    _replace(
        deck, {"399": "349", "可折叠随身带": "续航 12 小时", "机身 480 克": "内置 4000mAh 电池"}
    )
    for shape in _leaves(deck.slides[1]):
        if shape.name.startswith("Ellipse"):
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor.from_string("1E3A8A")


def _beautify(deck: Any) -> None:
    for slide in deck.slides:
        for run in slide.shapes.title.text_frame.paragraphs[0].runs:
            run.font.color.rgb = RGBColor.from_string("0F766E")


DECKS: dict[str, Callable[[Any], None]] = {
    "07-edit-deck": _edit_deck,
    "11-edit-built-deck": _edit_built,
    "15-beautify-deck": _beautify,
}


def _keep_layout(source: Path, answer: Path) -> None:
    """The reference answers also fit the old columns and lose the sparklines. Undo both."""
    before, book = load_workbook(source), load_workbook(answer)
    for sheet in before.worksheets:
        for letter in "ABCDEF":
            dimensions = book[sheet.title].column_dimensions
            dimensions.pop(letter, None)
            if letter in sheet.column_dimensions:
                dimensions[letter].width = sheet.column_dimensions[letter].width
    book.save(answer)
    name = "xl/worksheets/sheet1.xml"
    with ZipFile(source) as package:
        extensions = ET.fromstring(package.read(name)).find("{*}extLst")
    if extensions is not None:
        with ZipFile(answer) as package:
            parts = {n: package.read(n) for n in package.namelist()}
        root = ET.fromstring(parts[name])
        root.append(extensions)
        parts[name] = ET.tostring(root)
        with ZipFile(answer, "w") as package:
            for part, data in parts.items():
                package.writestr(part, data)


def _solve(task: tasks.Task, source: Path, workspace: Path) -> Path:
    if task.kind != "pptx":
        solutions = WORD if task.kind == "docx" else EXCEL
        answer = solutions[task.name](source.parent, workspace)
        if task.kind == "xlsx":
            _keep_layout(source, answer)
        return answer
    deck = Presentation(str(source))
    DECKS[task.name](deck)
    answer = workspace / "answer.pptx"
    deck.save(str(answer))
    return answer


def _damage(task: tasks.Task, path: Path) -> None:
    """One change the request does not cover."""
    if task.kind == "pptx":
        deck = Presentation(str(path))
        run = deck.slides[-1].shapes.title.text_frame.paragraphs[0].runs[0]
        # A redesign may add words but not lose any.
        run.text = "" if "appearance:*" in (task.expect.may_change or []) else f"{run.text}（改）"
        deck.save(str(path))
    elif task.kind == "xlsx":
        book = load_workbook(path)
        book.worksheets[0]["Z40"] = "stray"
        book.save(path)
    else:
        document = Document(str(path))
        scope = task.expect.may_change or []
        part = document.sections[0].header if "body:*" in scope else document
        given = Document(str(next(p for p in task.inputs if p.name == task.expect.original)))
        old = {p.text for p in (*given.paragraphs, *given.sections[0].header.paragraphs)}
        paragraph = next(
            p
            for p in reversed(part.paragraphs)
            if p.runs and p.text.strip() and p.text in old and not any(t in p.text for t in scope)
        )
        paragraph.runs[-1].text += " stray"
        document.save(str(path))


@pytest.fixture(autouse=True)
def _no_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    def pages(path: Path, out: Path) -> dict[str, Any]:
        return {"ok": True, "pages": ["page-01.png"]}

    monkeypatch.setattr(docx_checks, "render_pages", pages)
    monkeypatch.setattr(xlsx_checks, "render_pages", pages)
    monkeypatch.setattr(pptx_checks, "render_deck", pages)


def _score(task: tasks.Task, folder: Path, case: str) -> dict[str, Any]:
    workspace = folder / "workspace"
    workspace.mkdir(parents=True)
    source = next(p for p in task.inputs if p.name == task.expect.original)
    shutil.copyfile(source, workspace / source.name)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)  # openpyxl on the sparklines
        if case in ("correct", "collateral"):
            answer = _solve(task, source, workspace)
        else:
            answer = workspace / f"answer.{task.kind}"
            shutil.copyfile(source, answer)
        if case in ("wrong_target", "collateral"):
            _damage(task, answer)
        delivery = Delivery()
        delivery.send(workspace, {"sent": [{"path": answer.name}]})
        delivery.reply(workspace, "Done.")
        result = {"status": "ok", "delivery": delivery.evidence()}
        (folder / "result.json").write_text(json.dumps(result), encoding="utf-8")
        return check_task(task, folder)


@pytest.mark.parametrize("name", EDITS)
def test_four_answers_get_four_verdicts(name: str, tmp_path: Path) -> None:
    reports = {
        case: _score(EDITS[name], tmp_path / case, case)
        for case in ("correct", "unchanged", "wrong_target", "collateral")
    }

    found = {case: report["verdict"] for case, report in reports.items()}
    assert found == {case: case for case in reports}, json.dumps(
        {c: [r["edit_correct"], r["kept_checks"], r["preservation"]] for c, r in reports.items()},
        ensure_ascii=False,
    )
    assert reports["collateral"]["edit_correct"] == {"ok": True, "failed": []}
    assert {case: report["outcome"] for case, report in reports.items()} == {
        "correct": "correct",
        "unchanged": "wrong_file_claimed_success",
        "wrong_target": "wrong_file_claimed_success",
        "collateral": "failed_preservation",
    }


def test_a_library_saving_a_deck_unchanged_changes_nothing(tmp_path: Path) -> None:
    """The first run of the comparison is unfair if an ordinary save already counts as damage."""
    source, folders, answer = (tmp_path / f"{n}.pptx" for n in ("source", "folders", "answer"))
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Plan"
    box = slide.shapes.add_shape(1, 0, 0, 914400, 914400)
    box.element.remove(box.element.txBody)
    deck.save(str(source))
    with ZipFile(source) as before, ZipFile(folders, "w") as after:
        after.writestr("ppt/", b"")
        for name in before.namelist():
            data = before.read(name)
            if name.endswith("slide1.xml"):
                data = data.replace(b"><p:", b">\n<p:").replace(b"><a:", b">\n  <a:")
            elif name.endswith("slide1.xml.rels"):
                data = data.replace(b'"../', b'"/ppt/')
            elif name == "[Content_Types].xml":
                data = data.replace(
                    b"</Types>", b'<Default Extension="gif" ContentType="image/gif"/></Types>'
                )
            after.writestr(name, data)
    task = tasks.Task(
        "save",
        tmp_path,
        "Change nothing.",
        [folders],
        tasks.Expect([["Plan"]], 1, 1, original=folders.name, may_change=[]),
    )
    deck = Presentation(str(folders))
    for shape in deck.slides[0].shapes:
        assert shape.text_frame is not None  # Reading adds an empty text body to the box.
    deck.save(str(answer))
    assert preservation(task, answer)["preservation"]["changed"] == {}

    deck.slides[0].shapes[1].text_frame.text = "New"
    deck.save(str(answer))
    assert preservation(task, answer)["preservation"]["collateral_changes"] == 1


def test_an_inserted_slide_grants_nothing_on_the_slides_that_were_there(tmp_path: Path) -> None:
    task = EDITS["07-edit-deck"]
    source, answer = task.inputs[0], tmp_path / "answer.pptx"

    def changed(edit: Callable[[Any], None]) -> dict[str, int]:
        deck = Presentation(str(source))
        _edit_deck(deck)
        edit(deck)
        deck.save(str(answer))
        return preservation(task, answer)["preservation"]["changed"]

    def reorder(deck: Any) -> None:
        order = deck.slides._sldIdLst
        order.append(order[0])

    def drop(deck: Any) -> None:
        order = deck.slides._sldIdLst
        deck.part.drop_rel(order[0].rId)
        order.remove(order[0])

    assert changed(lambda deck: None) == {}
    assert changed(reorder)
    assert changed(lambda deck: setattr(deck, "slide_width", deck.slide_width + 914400)) == {
        "ppt/presentation.xml": 1
    }
    assert "slide ppt/slides/slide1.xml" in changed(drop)


def test_a_rebuilt_redesign_is_held_to_its_content(tmp_path: Path) -> None:
    task = EDITS["15-beautify-deck"]
    source, answer = task.inputs[0], tmp_path / "answer.pptx"

    def changed(lose: str) -> dict[str, int]:
        deck = Presentation(str(source))
        order = deck.slides._sldIdLst
        for number, reference in enumerate(order):
            reference.set("id", str(900 + number))  # As a deck built from scratch has.
        _beautify(deck)
        _replace(deck, {lose: ""})
        deck.save(str(answer))
        return preservation(task, answer)["preservation"]["changed"]

    assert changed("no such words") == {}
    assert any("门店与团队" in key for key in changed("门店与团队"))

    # A label deleted from a table is lost even though a sentence elsewhere has the word.
    deck = Presentation(str(source))
    cells = [
        cell
        for slide in deck.slides
        for shape in slide.shapes
        if shape.has_table
        for row in shape.table.rows
        for cell in row.cells
    ]
    next(cell for cell in cells if cell.text == "南京").text = ""
    deck.save(str(answer))
    assert "slide text '南京'" in preservation(task, answer)["preservation"]["changed"]

    # A figure that ends up in another city's row is wrong although no text is gone.
    deck = Presentation(str(source))
    table = next(s.table for slide in deck.slides for s in slide.shapes if s.has_table)
    first, second = table.cell(1, 1), table.cell(2, 1)
    first.text, second.text = second.text, first.text
    deck.save(str(answer))
    moved = preservation(task, answer)["preservation"]["changed"]
    assert len(moved) == 2 and all(key.startswith("table value ") for key in moved)

    # The unit from the heading may be repeated next to it.
    first.text, second.text = second.text + " 万元", first.text
    deck.save(str(answer))
    assert preservation(task, answer)["preservation"]["changed"] == {}

    # Joining a title and a sentence into one paragraph keeps both.
    deck = Presentation(str(source))
    slide = deck.slides[1]
    frame = max(
        (s.text_frame for s in _leaves(slide) if s.has_text_frame), key=lambda f: len(f.text)
    )
    frame.paragraphs[0].runs[0].text = slide.shapes.title.text + frame.paragraphs[0].runs[0].text
    slide.shapes.title.text = ""
    deck.save(str(answer))
    assert preservation(task, answer)["preservation"]["changed"] == {}

    # So does cutting a sentence into cards with the figure on top. New wording doesn't.
    def cards(*words: str) -> dict[str, int]:
        deck = Presentation(str(source))
        frame = next(
            s.text_frame for s in _leaves(deck.slides[5]) if s.has_text_frame and "15 家" in s.text
        )
        paragraph = next(p for p in frame.paragraphs if "15 家" in p.text)
        paragraph.text = words[0]
        for word in words[1:]:
            frame.add_paragraph().text = word
        deck.save(str(answer))
        return preservation(task, answer)["preservation"]["changed"]

    assert cards("15 家", "新开门店", "重点在杭州和苏州") == {}
    assert cards("15 家", "新店", "重点在杭州和苏州")
    report = {check: {"ok": True} for check in ("opens", "facts", "pages", "restyled")}
    assert split_checks(task, {**report, "inventions": {"count": 0}}) == ([], [])
    assert split_checks(task, {**report, "inventions": {"count": 1}}) == ([], ["inventions"])

    # Edit Data opens the chart's workbook, so its numbers have to survive as well.
    deck = Presentation(str(source))
    chart = next(s.chart for slide in deck.slides for s in slide.shapes if s.has_chart)
    part = chart.part.chart_workbook.xlsx_part
    book = load_workbook(BytesIO(part.blob))
    book.worksheets[0]["B2"] = 999999
    saved = BytesIO()
    book.save(saved)
    part._blob = saved.getvalue()
    deck.save(str(answer))
    assert preservation(task, answer)["preservation"]["changed"] == {"chart series 1": 1}

    deck = Presentation(str(source))
    chart = next(s.chart for slide in deck.slides for s in slide.shapes if s.has_chart)
    points = chart._chartSpace.xpath(".//c:ser/c:val//c:pt/c:v")
    numbers = [point.text for point in points]
    for point, number in zip(points, reversed(numbers), strict=True):
        point.text = number
    deck.save(str(answer))
    assert preservation(task, answer)["preservation"]["changed"] == {"chart series 1": 1}


def test_new_text_in_the_wrong_style_is_a_failed_edit_not_damage(tmp_path: Path) -> None:
    task = EDITS["04-letter-on-template"]
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    answer = _solve(task, task.inputs[0], workspace)
    document = Document(str(answer))
    for paragraph in document.paragraphs:
        paragraph.style = document.styles["Normal"]
    document.save(str(answer))
    report = docx_checks.check_document(task, answer, workspace, tmp_path / "render")

    assert split_checks(task, report) == (["style_uses"], [])


def test_a_replaced_title_is_named_as_the_loss(tmp_path: Path) -> None:
    source, answer = tmp_path / "source.pptx", tmp_path / "answer.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    title = slide.shapes.title
    title.text = "Draft"
    deck.save(str(source))
    number = title.shape_id
    title.element.getparent().remove(title.element)
    slide.shapes.add_textbox(0, 0, 914400, 914400).text_frame.text = "Final"
    slide.shapes[-1].element.nvSpPr.cNvPr.set("id", "90")
    deck.save(str(answer))
    expect = tasks.Expect(
        [["Final"]], 1, 1, original=source.name, may_change=["Draft"], absent=["Draft"]
    )
    task = tasks.Task("title", tmp_path, "Rename it.", [source], expect, edit_checks=("facts",))

    report = preservation(task, answer)["preservation"]

    assert f"title slide 1 shape {number}" in report["changed"]
    assert report["collateral_changes"] and "error" not in report


def test_a_fact_the_original_held_is_not_evidence_about_the_edit() -> None:
    task = EDITS["11-edit-built-deck"]
    report = {
        "opens": {"ok": True},
        "facts": {"ok": False, "missing": ["1,000"], "forbidden_present": []},
        "pages": {"ok": True},
        "fills": {"ok": True},
    }
    assert split_checks(task, report) == ([], ["facts"])
    report["facts"]["missing"] = ["349 元"]
    assert split_checks(task, report) == (["facts"], [])


def _changed_words(task: tasks.Task, answer: Path, edit: Callable[[Any], None]) -> list[str]:
    document = Document(str(answer))
    edit(document)
    copy = answer.with_name("copy.docx")
    document.save(str(copy))
    return list(preservation(task, copy)["preservation"]["changed"])


def _bookmark(paragraph: Any, name: str) -> None:
    for tag, attributes in (("bookmarkStart", {"name": name}), ("bookmarkEnd", {})):
        mark = OxmlElement(f"w:{tag}", {qn("w:id"): "905"})
        for key, value in attributes.items():
            mark.set(qn(f"w:{key}"), value)
        paragraph._p.append(mark)


def test_a_contents_list_may_mark_the_headings_it_points_to(tmp_path: Path) -> None:
    task = EDITS["07-restructure"]
    answer = _solve(task, task.inputs[0], tmp_path)

    def heading(document: Any) -> Any:
        return next(p for p in document.paragraphs if p.text == "Expenses" and p.runs)

    def contents(document: Any) -> None:
        _bookmark(heading(document), "_Toc500000005")
        document.styles.add_style("toc 1", WD_STYLE_TYPE.PARAGRAPH)
        document.settings.element.append(OxmlElement("w:updateFields"))

    assert _changed_words(task, answer, contents) == []
    assert _changed_words(task, answer, lambda d: _bookmark(heading(d), "mine"))
    assert _changed_words(
        task, answer, lambda d: d.styles.add_style("Fancy", WD_STYLE_TYPE.PARAGRAPH)
    ) == ["style Fancy"]


def test_a_library_may_sign_a_file_nobody_signed_but_not_replace_its_author(tmp_path: Path) -> None:
    task = EDITS["05-edit-budget"]
    source, answer = tmp_path / task.inputs[0].name, tmp_path / "answer.xlsx"
    task = replace(task, inputs=[source])

    def changed(before: str | None, after: str | None) -> list[str]:
        book = load_workbook(EDITS["05-edit-budget"].inputs[0])
        for path, author, year in ((source, before, 2019), (answer, after, 2026)):
            book.properties.creator = author
            book.properties.lastModifiedBy = author
            book.properties.created = datetime(year, 1, 1)
            book.save(path)
        return list(preservation(task, answer)["preservation"]["changed"])

    assert changed(None, "openpyxl") == []
    assert changed("Finance", "openpyxl") == ["document property creator"]
    assert changed("Finance", None) == ["document property creator"]


def test_a_tracked_insertion_marks_the_paragraph_before_it(tmp_path: Path) -> None:
    task = EDITS["03-tracked-contract"]
    answer = _solve(task, task.inputs[0], tmp_path)

    def mark(tag: str) -> Callable[[Any], None]:
        def edit(document: Any) -> None:
            paragraph = next(p for p in document.paragraphs if p.text.startswith("Either party"))
            properties = OxmlElement("w:rPr")
            properties.append(OxmlElement(f"w:{tag}"))
            paragraph._p.get_or_add_pPr().append(properties)

        return edit

    assert _changed_words(task, answer, mark("ins")) == []
    assert _changed_words(task, answer, mark("del"))


def test_new_save_ids_in_a_header_are_not_damage(tmp_path: Path) -> None:
    task = EDITS["04-letter-on-template"]
    answer = _solve(task, task.inputs[0], tmp_path)

    def identify(document: Any) -> None:
        for paragraph in document.sections[0].header.paragraphs:
            paragraph._p.set(
                "{http://schemas.microsoft.com/office/word/2010/wordml}paraId", "0A1B2C3D"
            )
            paragraph._p.set(qn("w:rsidR"), "00AB12CD")

    assert _changed_words(task, answer, identify) == []


def test_a_recolour_may_change_every_colour_but_no_layout(tmp_path: Path) -> None:
    task = EDITS["07-edit-deck"]
    source, answer = task.inputs[0], tmp_path / "answer.pptx"

    def changed(edit: Callable[[Any], None]) -> dict[str, int]:
        deck = Presentation(str(source))
        _edit_deck(deck)
        for part in (deck.slide_master, *deck.slides):
            part.background.fill.solid()
            part.background.fill.fore_color.rgb = RGBColor.from_string("0B3B2E")
        for slide in deck.slides:
            for run in slide.shapes.title.text_frame.paragraphs[0].runs:
                run.font.color.rgb = RGBColor.from_string("FFFFFF")
        deck.core_properties.revision = 9
        edit(deck)
        deck.save(str(answer))
        return preservation(task, answer)["preservation"]["changed"]

    def bigger(deck: Any) -> None:
        deck.slides[2].shapes.title.text_frame.paragraphs[0].runs[0].font.size = 508000

    def move(deck: Any) -> None:
        deck.slides[2].shapes.title.left = 914400

    assert changed(lambda deck: None) == {}
    assert changed(bigger) == {"text slide 3 shape 2": 1}
    assert "left slide 3 shape 2" in changed(move)
    assert changed(lambda deck: deck.slides[2].shapes.add_shape(1, 0, 0, 914400, 9144))


def test_a_group_may_grow_with_the_label_in_it(tmp_path: Path) -> None:
    task = EDITS["11-edit-built-deck"]
    source, answer = task.inputs[0], tmp_path / "answer.pptx"

    def changed(label: int, group: int, shift: int = 0) -> dict[str, int]:
        deck = Presentation(str(source))
        box = next(s for s in deck.slides[1].shapes if s.name == "benefit-3")
        text = next(s for s in box.shapes if s.has_text_frame and "可折叠随身带" in s.text)
        text.width += label
        frame = box._element.grpSpPr.xfrm
        frame.ext.cx += group
        frame.chExt.cx += group
        frame.off.x += shift
        deck.save(str(answer))
        return preservation(task, answer)["preservation"]["changed"]

    assert changed(100, 100) == {}
    assert changed(0, 0, shift=914400)


def test_type_size_or_alignment_alone_is_a_new_design(tmp_path: Path) -> None:
    source, answer = EDITS["15-beautify-deck"].inputs[0], tmp_path / "answer.pptx"

    def restyled(**look: Any) -> bool:
        deck = Presentation(str(source))
        paragraph = deck.slides[1].shapes.title.text_frame.paragraphs[0]
        for name, value in look.items():
            setattr(paragraph if name == "alignment" else paragraph.runs[0].font, name, value)
        deck.save(str(answer))
        return bool(pptx_checks.check_restyled(source, answer, "design")["ok"])

    assert restyled(size=Pt(43))
    assert restyled(alignment=PP_ALIGN.RIGHT)
    assert not restyled(language_id=MSO_LANGUAGE_ID.FRENCH)

    deck = Presentation(str(source))
    first, second = list(deck.slides[1].shapes)[:2]
    first.left, first.top, second.left, second.top = second.left, second.top, first.left, first.top
    deck.save(str(answer))
    assert pptx_checks.check_restyled(source, answer, "design")["ok"]
