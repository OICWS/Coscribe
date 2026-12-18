"""A Doc written out for Word (decision 0025): the nearest thing the writer's subset can hold."""

from __future__ import annotations

import io
import zipfile

import pytest
from docx import Document
from docx.oxml.ns import qn

from coscribe.tools import docx_from_markdown, docx_markdown

DOC = """---
coscribe: doc
---

# Launch plan

We ship *first* in **May**.

> [!WARNING]
> Budget is not final.
>
> Ask finance.

- one
- two

![the chart](plan.doc/assets/chart.png)

---

- [ ] book the room
- [x] send the invite

```chart
bar Sales
| q | n |
| --- | --- |
| Q1 | 3 |
```

<div>raw</div>

```
code line
```
"""


def test_a_doc_becomes_the_markdown_subset_word_takes() -> None:
    out = docx_markdown(DOC)

    assert out.startswith("# Launch plan\n\nWe ship *first* in **May**.")
    assert "§callout:WARNING:Warning§\n\nBudget is not final.\n\nAsk finance.\n\n§/callout§" in out
    assert "- one\n- two" in out
    assert "[Picture: the chart]" in out and "plan.doc/assets" not in out
    assert "§chart:bar:Sales§\n\n| q | n |\n| --- | --- |\n| Q1 | 3 |" in out
    assert "- ☐ book the room\n- ☑ send the invite" in out
    assert "<div>" not in out and "```" not in out and "code line" in out
    assert "coscribe: doc" not in out


def test_the_export_is_a_word_file_with_the_doc_in_it() -> None:
    data = docx_from_markdown(docx_markdown(DOC))

    texts = [p.text for p in Document(io.BytesIO(data)).paragraphs]
    assert "Launch plan" in texts and any("Budget is not final." in t for t in texts)
    assert not Document(io.BytesIO(data)).tables


def _word_file() -> Document:
    return Document(io.BytesIO(docx_from_markdown(docx_markdown(DOC))))


def test_a_callout_is_framed_in_its_colour_with_its_label_and_no_marker_is_left() -> None:
    document = _word_file()

    paragraphs = {p.text: p for p in document.paragraphs}
    label = paragraphs["WARNING"]
    assert "w:pBdr" in label._p.xml and "D98A00" in label._p.xml and "w:shd" in label._p.xml
    assert "w:pBdr" in paragraphs["Ask finance."]._p.xml
    assert not any("§" in p.text for p in document.paragraphs)


def test_a_chart_is_a_native_chart_and_its_table_is_gone() -> None:
    document = _word_file()

    parts = {str(part.partname) for part in document.part.package.iter_parts()}
    assert "/word/charts/chart1.xml" in parts
    assert not document.tables


def test_a_task_item_has_its_box_and_no_bullet() -> None:
    paragraphs = {p.text: p for p in _word_file().paragraphs}

    task = paragraphs["☐ book the room"]
    assert 'w:numId w:val="0"' in task._p.xml
    assert 'w:numId w:val="0"' not in paragraphs["one"]._p.xml


def test_plus_bullets_and_paren_numbers_stay_lists() -> None:
    source = "---\ncoscribe: doc\n---\n\n+ one\n+ two\n\nThen\n\n1) first\n2) second\n"
    document = Document(io.BytesIO(docx_from_markdown(docx_markdown(source))))

    paragraphs = {p.text: p for p in document.paragraphs}
    assert set(paragraphs) == {"one", "two", "Then", "first", "second"}
    styles = {text: p.style.name for text, p in paragraphs.items()}
    assert styles["one"] == styles["two"] == "List Bullet"
    assert styles["first"] == styles["second"] == "List Number"


def test_a_table_without_outer_pipes_stays_a_table() -> None:
    source = "---\ncoscribe: doc\n---\n\nName | Value\n--- | ---\nA | B\nC | D\n"
    document = Document(io.BytesIO(docx_from_markdown(docx_markdown(source))))

    (table,) = document.tables
    assert [[cell.text for cell in row.cells] for row in table.rows] == [
        ["Name", "Value"],
        ["A", "B"],
        ["C", "D"],
    ]


@pytest.mark.parametrize(
    "rows",
    ["q | n\n--- | ---\nQ1 | 3\nQ2 | 5", "q | n\nQ1 | 3\nQ2 | 5"],
    ids=["with a separator", "without one"],
)
def test_a_chart_without_outer_pipes_is_still_a_chart(rows: str) -> None:
    source = f"---\ncoscribe: doc\n---\n\n```chart\nbar Sales\n{rows}\n```\n"
    document = Document(io.BytesIO(docx_from_markdown(docx_markdown(source))))

    parts = {str(part.partname) for part in document.part.package.iter_parts()}
    assert "/word/charts/chart1.xml" in parts
    assert not document.tables


def test_a_chart_without_data_keeps_its_title_over_the_table() -> None:
    source = "---\ncoscribe: doc\n---\n\n```chart\nbar Empty\n| q |\n| --- |\n```\n"
    document = Document(io.BytesIO(docx_from_markdown(docx_markdown(source))))

    assert [p.text for p in document.paragraphs] == ["Empty"]


def test_a_horizontal_rule_is_a_hairline_not_dashes() -> None:
    source = "---\ncoscribe: doc\n---\n\nAbove\n\n---\n\nBelow\n"
    document = Document(io.BytesIO(docx_from_markdown(docx_markdown(source))))

    rule = next(p for p in document.paragraphs if "w:bottom" in p._p.xml)
    assert rule.text == "" and not any("---" in p.text for p in document.paragraphs)


def test_a_callout_is_kept_with_its_label_across_a_page() -> None:
    label, body, last = (p for p in _word_file().paragraphs if "<w:left " in p._p.xml)

    assert "w:keepNext" in label._p.xml and "w:keepNext" in body._p.xml
    assert "w:keepNext" not in last._p.xml


def test_chinese_italic_inline_code_and_links_are_formatting_not_markers() -> None:
    source = (
        "---\ncoscribe: doc\n---\n\n"
        "语气轻一点用*斜体*，字段名用 `order_id`，引用加 [国家统计局](https://www.stats.gov.cn)。\n"
    )
    document = Document(io.BytesIO(docx_from_markdown(docx_markdown(source))))
    (paragraph,) = document.paragraphs
    xml = paragraph._p.xml

    assert "*" not in paragraph.text and "`" not in paragraph.text and "](" not in xml
    assert next(r for r in paragraph.runs if r.text == "斜体").italic
    assert next(r for r in paragraph.runs if r.text == "order_id").font.name == "Consolas"
    (link,) = paragraph._p.findall(qn("w:hyperlink"))
    assert "国家统计局" in link.xml
    assert document.part.rels[link.get(qn("r:id"))].target_ref == "https://www.stats.gov.cn"


def test_word_export_keeps_reference_targets_and_html_text() -> None:
    source = """---
coscribe: doc
---

See [details][REPORT], [report][] and [report]. Keep `[report]` literal.

<div><p>Income &amp; <b>expenses</b></p><p>**Draft**<br>June</p></div>

[report]: https://example.org/annual?y=2026&amp;m=6 "Annual report"
"""
    document = Document(io.BytesIO(docx_from_markdown(docx_markdown(source))))
    paragraph, html = document.paragraphs
    links = paragraph._p.findall(qn("w:hyperlink"))
    assert [link.text for link in links] == ["details", "report", "report"]
    assert [document.part.rels[link.get(qn("r:id"))].target_ref for link in links] == [
        "https://example.org/annual?y=2026&m=6"
    ] * 3
    assert "[report]" in paragraph.text
    assert html.text == "Income & expenses\n**Draft**\nJune"


def test_a_paragraph_ending_in_a_colon_keeps_with_the_chart_it_introduces() -> None:
    source = (
        "---\ncoscribe: doc\n---\n\nAbove.\n\n构成比例用饼图：\n\n"
        "```chart\npie Sources\n| s | n |\n| --- | --- |\n| A | 3 |\n| B | 5 |\n```\n"
    )
    document = Document(io.BytesIO(docx_from_markdown(docx_markdown(source))))
    paragraphs = {p.text: p for p in document.paragraphs}

    assert "w:keepNext" in paragraphs["构成比例用饼图："]._p.xml
    assert "w:keepNext" not in paragraphs["Above."]._p.xml


def test_a_chart_takes_the_doc_panels_colours_and_one_series_has_no_legend() -> None:
    source = (
        "---\ncoscribe: doc\n---\n\n"
        "```chart\nline Orders\n| w | n |\n| --- | --- |\n| W1 | 3 |\n| W2 | 5 |\n```\n"
    )
    data = docx_from_markdown(docx_markdown(source))
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        chart = package.read("word/charts/chart1.xml").decode()

    assert 'val="4F6EF7"' in chart
    assert "<c:legend>" not in chart


def test_word_keeps_fenced_code_and_hard_breaks_but_joins_soft_wraps() -> None:
    source = (
        "---\ncoscribe: doc\n---\n\n"
        "```python\nif ready:\n    run()\n\n# **literal**\n```\n\n"
        "To: **Dana**  \nFrom: Lee\\\nOne soft\nwrap.\n"
    )
    document = Document(io.BytesIO(docx_from_markdown(docx_markdown(source))))
    assert [p.text for p in document.paragraphs] == [
        "if ready:\n    run()\n\n# **literal**",
        "To: Dana\nFrom: Lee\nOne soft wrap.",
    ]
    assert any(run.bold and run.text == "Dana" for run in document.paragraphs[1].runs)


def test_bold_across_a_hard_break_stays_bold_in_word() -> None:
    source = "---\ncoscribe: doc\n---\n\n**First line  \nsecond line**\n"
    document = Document(io.BytesIO(docx_from_markdown(docx_markdown(source))))

    (paragraph,) = document.paragraphs
    assert paragraph.text == "First line\nsecond line"
    assert [r.text for r in paragraph.runs if r.bold] == ["First line\nsecond line"]
    assert len(paragraph._p.findall(".//" + qn("w:br"))) == 1


def test_a_link_crossing_a_hard_break_keeps_the_break_inside_the_link() -> None:
    source = "---\ncoscribe: doc\n---\n\n[Link  \ntext](https://example.org)\n"
    document = Document(io.BytesIO(docx_from_markdown(docx_markdown(source))))
    (link,) = document.paragraphs[0]._p.findall(qn("w:hyperlink"))
    assert len(link.findall(".//" + qn("w:br"))) == 1


def test_only_breaks_outside_inline_code_become_word_breaks() -> None:
    source = "---\ncoscribe: doc\n---\n\nSee `C:\\\nUsers`  \nNext line\n"
    document = Document(io.BytesIO(docx_from_markdown(docx_markdown(source))))
    (paragraph,) = document.paragraphs
    assert paragraph.text == "See C:\\ Users\nNext line"
    assert next(r for r in paragraph.runs if r.text == "C:\\ Users").font.name == "Consolas"


def test_doc_headings_and_mixed_nesting_survive_in_word() -> None:
    source = """---
coscribe: doc
---

Intro.

Section
===

Details
-------

#### Four

##### Five

###### Six

1. First
   - Second
     1. Third
   - [x] Checked
2. Next

> A
>> B
>>> C

- Item

  > Quoted
  >
  > - Inside
"""
    document = Document(io.BytesIO(docx_from_markdown(docx_markdown(source))))
    paragraphs = {p.text: p for p in document.paragraphs}
    for level, text in [(1, "Section"), (2, "Details"), (4, "Four"), (5, "Five"), (6, "Six")]:
        assert paragraphs[text].style.name == f"Heading {level}"
    for level, text in enumerate(("First", "Second", "Third")):
        assert paragraphs[text]._p.pPr.numPr.ilvl.val == level
    assert paragraphs["First"]._p.pPr.numPr.numId.val == paragraphs["Next"]._p.pPr.numPr.numId.val
    assert [paragraphs[t].paragraph_format.left_indent.pt for t in ("A", "B", "C")] == [18, 36, 54]
    assert paragraphs["Quoted"].paragraph_format.left_indent.pt == 36
    assert paragraphs["☑ Checked"].paragraph_format.left_indent.pt == 36
    assert paragraphs["Inside"]._p.pPr.numPr.ilvl.val == 2


def test_a_table_inside_a_quote_stays_a_word_table() -> None:
    source = """---
coscribe: doc
---

> Intro
>
> | City | Count |
> | --- | --- |
> | London | 4 |
>
> After
"""
    document = Document(io.BytesIO(docx_from_markdown(docx_markdown(source))))
    (table,) = document.tables
    assert [[cell.text for cell in row.cells] for row in table.rows] == [
        ["City", "Count"],
        ["London", "4"],
    ]
    assert [p.text for p in document.paragraphs] == ["Intro", "After"]


def test_headings_in_quotes_and_list_items_keep_both_levels() -> None:
    source = "---\ncoscribe: doc\n---\n\n> ## Section\n\n- Parent\n  - #### Detail\n"
    document = Document(io.BytesIO(docx_from_markdown(docx_markdown(source))))
    section, parent, detail = document.paragraphs
    assert (section.text, section.style.name) == ("Section", "Heading 2")
    assert section.paragraph_format.left_indent.pt == 18
    assert parent.text == "Parent"
    assert (detail.text, detail.style.name) == ("Detail", "Heading 4")
    assert detail._p.pPr.numPr.ilvl.val == 1


def test_a_wide_picture_in_a_table_fits_its_cell_and_keeps_its_proportions() -> None:
    from docx.shared import Twips
    from PIL import Image

    picture = io.BytesIO()
    Image.new("RGB", (1200, 300), "blue").save(picture, "PNG")
    marker = "§picture:" + "0" * 32 + "§"
    table = f"| Chart | Explanation |\n| --- | --- |\n| {marker} | Details |\n"
    data = docx_from_markdown(table, pictures={marker: (picture.getvalue(), "Sales")})
    doc = Document(io.BytesIO(data))
    (image,) = doc.inline_shapes
    cell = doc.tables[0].cell(1, 0)
    assert image.width == cell.width - Twips(200)
    assert image.height == round(image.width / 4)


def test_a_quoted_picture_leaves_room_for_the_paragraph_indent() -> None:
    from docx.shared import Twips
    from PIL import Image

    picture = io.BytesIO()
    Image.new("RGB", (1200, 300), "blue").save(picture, "PNG")
    marker = "§picture:" + "1" * 32 + "§"
    source = "---\ncoscribe: doc\n---\n\n> > ![Sales](plan.doc/assets/plot.png)\n"
    text = docx_markdown(source, picture=lambda src, alt: marker)
    doc = Document(
        io.BytesIO(docx_from_markdown(text, pictures={marker: (picture.getvalue(), "Sales")}))
    )
    section = doc.sections[0]
    available = section.page_width - section.left_margin - section.right_margin
    (image,) = doc.inline_shapes
    assert doc.paragraphs[0].paragraph_format.left_indent == Twips(720)
    assert image.width == available - Twips(720)


def _doc_faces(body: str) -> list[tuple[str, str, str]]:
    source = f"---\ncoscribe: doc\n---\n\n{body}\n"
    doc = Document(io.BytesIO(docx_from_markdown(docx_markdown(source))))
    defaults = doc.styles.element.find(qn("w:docDefaults")).find(qn("w:rPrDefault"))
    styles = [
        defaults,
        *(doc.styles[key].element for key in ("Title", "Heading 1", "Heading 2", "Heading 3")),
    ]
    faces = []
    for style in styles:
        fonts = style.find(qn("w:rPr")).find(qn("w:rFonts"))
        faces.append(
            (fonts.get(qn("w:ascii")), fonts.get(qn("w:hAnsi")), fonts.get(qn("w:eastAsia")))
        )
    return faces


def test_doc_matches_chinese_headings_and_body_digits() -> None:
    faces = _doc_faces(
        "## 第 1 页 · 封面\n\n2026 年 12 月 18 日\n\n"
        "## 第 2 页 · 执行进度 74%\n\n已完成 74 项，共 100 项。"
    )
    face = faces[0][2]
    assert face in ("微软雅黑", "PingFang SC", "Noto Sans CJK SC")
    assert faces == [(face, face, face)] * 5


def test_english_doc_keeps_latin_fonts() -> None:
    assert (
        _doc_faces("## Page 2 · Progress 74%\n\n74 of 100")
        == [("Calibri", "Calibri", "微软雅黑")] * 5
    )


def test_doc_word_face_follows_installed_fonts(monkeypatch: pytest.MonkeyPatch) -> None:
    from pathlib import Path

    from coscribe.tools.office.docx._style import _chinese_doc_face

    installed: set[str] = set()
    monkeypatch.setattr(Path, "is_file", lambda path: path.name in installed)
    assert _chinese_doc_face() == "微软雅黑"
    installed.add("NotoSansCJK-Regular.ttc")
    assert _chinese_doc_face() == "Noto Sans CJK SC"
    installed.add("PingFang.ttc")
    assert _chinese_doc_face() == "PingFang SC"
    installed.add("msyh.ttc")
    assert _chinese_doc_face() == "微软雅黑"
