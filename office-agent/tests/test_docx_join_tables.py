"""EditDocumentStructure's join_tables: a table shown in two pieces becomes one, its columns kept
where they were; and a document whose shapes sit in mc:AlternateContent can be edited at all."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from docx.shared import Twips
from lxml import etree

from coscribe.tools._ooxml_validate import ooxml_errors
from coscribe.tools.office.document_tools import build_document_tools

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"


def _tools(root: Path) -> dict[str, Any]:
    return {tool.__name__: tool for tool in build_document_tools(root)}  # type: ignore[attr-defined]


def _table(document: Any, widths: list[int], rows: list[list[tuple[str, int]]]) -> Any:
    """A table on a grid of `widths` (twips) whose rows list (text, columns spanned)."""
    table = document.add_table(rows=len(rows), cols=len(widths))
    table.style = document.styles["Table Grid"]
    for column, width in zip(table.columns, widths, strict=True):
        column.width = Twips(width)
    for row, cells in zip(table.rows, rows, strict=True):
        column = 0
        for text, span in cells:
            cell = row.cells[column]
            if span > 1:
                cell = cell.merge(row.cells[column + span - 1])
            cell.text = text
            column += span
    return table


def _split_document(path: Path) -> None:
    """A three-column table, then a second one floating beside it on two columns whose right
    edge is 4 twips off the first one's, as WPS leaves a table split around a picture."""
    document = Document()
    document.add_paragraph("Profile")
    _table(document, [700, 1300, 1000], [[("Level", 1), ("Basics", 1), ("Done", 1)]])
    second = _table(
        document, [700, 2304], [[("Focus", 1), ("Plans", 1)], [("Hard", 1), ("Maps", 1)]]
    )
    floating = etree.SubElement(second._tbl.tblPr, f"{_W}tblpPr")
    floating.set(f"{_W}tblpY", "266")
    document.add_paragraph("After")
    document.save(str(path))


def _spans(table: Any) -> list[list[int]]:
    rows = []
    for row in table.iter(f"{_W}tr"):
        spans = []
        for cell in row.iter(f"{_W}tc"):
            span = cell.find(f"{_W}tcPr/{_W}gridSpan")
            spans.append(int(span.get(f"{_W}val")) if span is not None else 1)
        rows.append(spans)
    return rows


def test_a_split_table_joins_into_one_on_a_grid_with_both_tables_columns(tmp_path: Path):
    _split_document(tmp_path / "plan.docx")

    result = _tools(tmp_path)["EditDocumentStructure"](
        path="plan.docx", operations=[{"op": "join_tables", "table": "Basics"}]
    )

    tables = Document(str(tmp_path / "plan.docx")).tables
    assert len(tables) == 1
    table = tables[0]._tbl
    assert [r[0].text for r in [row.cells for row in tables[0].rows]] == ["Level", "Focus", "Hard"]
    widths = [int(c.get(f"{_W}w")) for c in table.find(f"{_W}tblGrid")]
    assert widths == [700, 1300, 1000]  # the second table's 3004 edge snapped onto 3000
    assert _spans(table) == [[1, 1, 1], [1, 2], [1, 2]]
    assert table.find(f"{_W}tblPr/{_W}tblpPr") is None  # the first table's properties
    assert result["done"] == [
        "operation 1 (join_tables): joined 2 row(s) onto the table, which now has 3 rows"
    ]


def test_columns_only_the_second_table_has_are_added_to_the_grid(tmp_path: Path):
    document = Document()
    _table(document, [1000, 2000], [[("Name", 1), ("Notes", 1)]])
    _table(document, [1000, 500, 1500], [[("Week", 1), ("Mon", 1), ("Tue", 1)]])
    document.save(str(tmp_path / "t.docx"))

    _tools(tmp_path)["EditDocumentStructure"](
        path="t.docx", operations=[{"op": "join_tables", "table": "Notes"}]
    )

    table = Document(str(tmp_path / "t.docx")).tables[0]._tbl
    assert [int(c.get(f"{_W}w")) for c in table.find(f"{_W}tblGrid")] == [1000, 500, 1500]
    assert _spans(table) == [[1, 2], [1, 1, 1]]


def test_a_table_not_followed_by_another_is_refused_and_the_file_stays(tmp_path: Path):
    _split_document(tmp_path / "plan.docx")
    before = (tmp_path / "plan.docx").read_bytes()
    tools = _tools(tmp_path)

    with pytest.raises(ValueError, match="not followed by another table"):
        tools["EditDocumentStructure"](
            path="plan.docx", operations=[{"op": "join_tables", "table": "Maps"}]
        )
    with pytest.raises(ValueError, match="no table holds"):
        tools["EditDocumentStructure"](
            path="plan.docx", operations=[{"op": "join_tables", "table": "Nowhere"}]
        )
    assert (tmp_path / "plan.docx").read_bytes() == before


def test_a_shape_wrapped_in_alternate_content_is_judged_by_its_fallback():
    document = Document()
    run = document.add_paragraph("Logo").runs[0]._r
    wrapper = etree.SubElement(run, f"{{{_MC}}}AlternateContent")
    choice = etree.SubElement(wrapper, f"{{{_MC}}}Choice", Requires="wps")
    etree.SubElement(choice, f"{_W}drawing")
    fallback = etree.SubElement(wrapper, f"{{{_MC}}}Fallback")
    etree.SubElement(fallback, f"{_W}t").text = "Logo"
    body = document.element

    assert ooxml_errors(body, schema_path=_wml()) == []
    broken = copy.deepcopy(body)
    for element in broken.iter(f"{{{_MC}}}Fallback"):
        etree.SubElement(element, f"{_W}tbl")  # a table has no place inside a run
    assert ooxml_errors(broken, schema_path=_wml()) != []


def _wml() -> Path:
    from coscribe.tools import _ooxml_validate

    return Path(_ooxml_validate._WML_XSD)


def test_the_structure_view_says_a_table_follows_another_and_floats(tmp_path: Path):
    _split_document(tmp_path / "plan.docx")

    view = _tools(tmp_path)["ReadDocument"](path="plan.docx", view="structure")

    lines = [line for line in view.splitlines() if line.startswith("table ")]
    assert "join_tables" not in lines[0]
    assert "floats beside the text" in lines[1]
    assert "follows the table above directly" in lines[1]
    assert "join_tables" in lines[1]


def test_the_text_view_says_where_a_table_follows_another(tmp_path: Path):
    _split_document(tmp_path / "plan.docx")
    tools = _tools(tmp_path)

    split = tools["ReadDocument"](path="plan.docx")
    tools["EditDocumentStructure"](
        path="plan.docx", operations=[{"op": "join_tables", "table": "Basics"}]
    )
    joined = tools["ReadDocument"](path="plan.docx")

    assert 'the one starting "Focus Plans Hard Maps"' in split and "join_tables" in split
    assert "join_tables" not in joined


_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"


def _two_tables(document: Any) -> tuple[Any, Any]:
    first = _table(document, [1000, 2000], [[("Name", 1), ("Notes", 1)]])
    second = _table(document, [1000, 2000], [[("Week", 1), ("Mon", 1)]])
    return first, second


def test_an_equation_between_the_tables_is_content_and_the_join_is_refused(tmp_path: Path):
    """Equation text sits in m:t, not w:t: a paragraph holding only an equation looked empty and
    was deleted along with the blank ones."""
    document = Document()
    first, _ = _two_tables(document)
    equation = document.add_paragraph()._p
    first._tbl.addnext(equation)
    math = etree.SubElement(etree.SubElement(equation, f"{_M}oMath"), f"{_M}r")
    etree.SubElement(math, f"{_M}t").text = "x"
    first._tbl.addnext(document.add_paragraph(" ")._p)  # a run of blank text stays empty
    document.save(str(tmp_path / "t.docx"))
    before = (tmp_path / "t.docx").read_bytes()

    with pytest.raises(ValueError, match="not followed by another table"):
        _tools(tmp_path)["EditDocumentStructure"](
            path="t.docx", operations=[{"op": "join_tables", "table": "Notes"}]
        )
    assert (tmp_path / "t.docx").read_bytes() == before


def test_rows_inside_a_content_control_are_refused_not_dropped(tmp_path: Path):
    document = Document()
    _, second = _two_tables(document)
    row = second._tbl.findall(f"{_W}tr")[0]
    content = etree.SubElement(etree.Element(f"{_W}sdt"), f"{_W}sdtContent")
    row.addprevious(content.getparent())
    content.append(row)
    document.save(str(tmp_path / "t.docx"))
    before = (tmp_path / "t.docx").read_bytes()

    with pytest.raises(ValueError, match="content control"):
        _tools(tmp_path)["EditDocumentStructure"](
            path="t.docx", operations=[{"op": "join_tables", "table": "Notes"}]
        )
    assert (tmp_path / "t.docx").read_bytes() == before


def test_cells_inside_a_content_control_are_refused_too(tmp_path: Path):
    document = Document()
    _, second = _two_tables(document)
    cell = second._tbl.findall(f"{_W}tr")[0].findall(f"{_W}tc")[0]
    content = etree.SubElement(etree.Element(f"{_W}sdt"), f"{_W}sdtContent")
    cell.addprevious(content.getparent())
    content.append(cell)
    document.save(str(tmp_path / "t.docx"))

    with pytest.raises(ValueError, match="content control"):
        _tools(tmp_path)["EditDocumentStructure"](
            path="t.docx", operations=[{"op": "join_tables", "table": "Notes"}]
        )


def test_a_tracked_grid_change_is_not_read_as_more_columns(tmp_path: Path):
    document = Document()
    first, _ = _two_tables(document)
    grid = first._tbl.find(f"{_W}tblGrid")
    change = etree.SubElement(grid, f"{_W}tblGridChange", {f"{_W}id": "1"})
    old = etree.SubElement(change, f"{_W}tblGrid")
    for width in (1500, 1500):
        etree.SubElement(old, f"{_W}gridCol", {f"{_W}w": str(width)})
    document.save(str(tmp_path / "t.docx"))

    _tools(tmp_path)["EditDocumentStructure"](
        path="t.docx", operations=[{"op": "join_tables", "table": "Notes"}]
    )

    table = Document(str(tmp_path / "t.docx")).tables[0]._tbl
    assert [int(c.get(f"{_W}w")) for c in table.find(f"{_W}tblGrid")] == [1000, 2000]


def test_a_sliver_column_that_would_leave_a_cell_no_width_is_refused(tmp_path: Path):
    document = Document()
    _table(document, [1000, 2000], [[("Name", 1), ("Notes", 1)]])
    _table(document, [970, 60, 1970], [[("Week", 1), ("x", 1), ("Mon", 1)]])
    document.save(str(tmp_path / "t.docx"))
    before = (tmp_path / "t.docx").read_bytes()

    with pytest.raises(ValueError, match="no width"):
        _tools(tmp_path)["EditDocumentStructure"](
            path="t.docx", operations=[{"op": "join_tables", "table": "Notes"}]
        )
    assert (tmp_path / "t.docx").read_bytes() == before


def test_bookmarks_between_the_second_tables_rows_move_with_them(tmp_path: Path):
    document = Document()
    _, second = _two_tables(document)
    row = second._tbl.findall(f"{_W}tr")[0]
    row.addprevious(etree.Element(f"{_W}bookmarkStart", {f"{_W}id": "7", f"{_W}name": "week"}))
    row.addnext(etree.Element(f"{_W}bookmarkEnd", {f"{_W}id": "7"}))
    document.save(str(tmp_path / "t.docx"))

    _tools(tmp_path)["EditDocumentStructure"](
        path="t.docx", operations=[{"op": "join_tables", "table": "Notes"}]
    )

    table = Document(str(tmp_path / "t.docx")).tables[0]._tbl
    tags = [child.tag.split("}")[1] for child in table][2:]
    assert tags == ["tr", "bookmarkStart", "tr", "bookmarkEnd"]
