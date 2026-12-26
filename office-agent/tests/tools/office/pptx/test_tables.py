import json
from pathlib import Path
from typing import Any

import pytest

from .helpers import (
    _tools_by_name,
)

# --- EditTableCell / MergeTableCells (Tier 1 #2: table editing) ---


def _table_deck(tmp_path: Path, tools: dict[str, object]) -> int:
    """Writes a 3-row x 3-col table deck (header + 2 data rows), returns
    the table's shape_index."""
    content = "# Table\n| A | B | C |\n| --- | --- | --- |\n| 1 | 2 | 3 |\n| 4 | 5 | 6 |\n"
    tools["WritePresentation"](path="deck.pptx", content=content)
    shapes = tools["ListShapes"](path="deck.pptx", slide=1)["shapes"]
    return next(s["index"] for s in shapes if s["is_table"])


def test_edit_pptx_table_cell_replaces_one_cell_leaves_others_alone(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    table_index = _table_deck(tmp_path, tools)

    result = tools["EditTableCell"](
        path="deck.pptx", slide=1, shape_index=table_index, row=1, col=1, text="CHANGED"
    )
    assert result["row"] == 1
    assert result["col"] == 1

    prs = Presentation(str(tmp_path / "deck.pptx"))
    table = list(prs.slides[0].shapes)[table_index].table
    assert table.cell(1, 1).text == "CHANGED"
    # Neighboring cells untouched.
    assert table.cell(1, 0).text == "1"
    assert table.cell(0, 1).text == "B"


def test_edit_pptx_table_cell_replaces_not_appends(tmp_path: Path) -> None:
    """Same real-world append-vs-replace bug class EditSlideText was
    fixed for -- writing to a cell that already has text must replace
    it, not garble it onto the end."""
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    table_index = _table_deck(tmp_path, tools)
    tools["EditTableCell"](
        path="deck.pptx", slide=1, shape_index=table_index, row=0, col=0, text="NEW"
    )

    prs = Presentation(str(tmp_path / "deck.pptx"))
    table = list(prs.slides[0].shapes)[table_index].table
    assert table.cell(0, 0).text == "NEW"


def test_edit_pptx_table_cell_rejects_out_of_range_cell(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    table_index = _table_deck(tmp_path, tools)
    with pytest.raises(ValueError, match="out of range"):
        tools["EditTableCell"](
            path="deck.pptx", slide=1, shape_index=table_index, row=9, col=0, text="x"
        )


def test_edit_pptx_table_cell_rejects_non_table_shape(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    table_index = _table_deck(tmp_path, tools)
    title_index = next(
        s["index"]
        for s in tools["ListShapes"](path="deck.pptx", slide=1)["shapes"]
        if not s["is_table"]
    )
    assert title_index != table_index
    with pytest.raises(ValueError, match="isn't a table"):
        tools["EditTableCell"](
            path="deck.pptx", slide=1, shape_index=title_index, row=0, col=0, text="x"
        )


def test_merge_pptx_table_cells_merges_a_row_span(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    table_index = _table_deck(tmp_path, tools)

    result = tools["MergeTableCells"](
        path="deck.pptx",
        slide=1,
        shape_index=table_index,
        start_row=0,
        start_col=0,
        end_row=0,
        end_col=2,
    )
    assert result["merged_range"] == {
        "start_row": 0,
        "start_col": 0,
        "end_row": 0,
        "end_col": 2,
    }

    prs = Presentation(str(tmp_path / "deck.pptx"))
    table = list(prs.slides[0].shapes)[table_index].table
    origin = table.cell(0, 0)
    assert origin.is_merge_origin is True
    assert origin.span_width == 3
    assert table.cell(0, 1).is_spanned is True
    assert table.cell(0, 2).is_spanned is True


def test_merge_pptx_table_cells_accepts_either_diagonal_order(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    table_index = _table_deck(tmp_path, tools)

    tools["MergeTableCells"](
        path="deck.pptx",
        slide=1,
        shape_index=table_index,
        start_row=1,
        start_col=2,
        end_row=0,
        end_col=1,
    )

    prs = Presentation(str(tmp_path / "deck.pptx"))
    table = list(prs.slides[0].shapes)[table_index].table
    assert table.cell(0, 1).span_width == 2
    assert table.cell(0, 1).span_height == 2


def test_merge_pptx_table_cells_rejects_out_of_range_cell(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    table_index = _table_deck(tmp_path, tools)
    with pytest.raises(ValueError, match="out of range"):
        tools["MergeTableCells"](
            path="deck.pptx",
            slide=1,
            shape_index=table_index,
            start_row=0,
            start_col=0,
            end_row=9,
            end_col=0,
        )


def test_merge_pptx_table_cells_rejects_range_already_containing_a_merge(
    tmp_path: Path,
) -> None:
    tools = _tools_by_name(tmp_path)
    table_index = _table_deck(tmp_path, tools)
    tools["MergeTableCells"](
        path="deck.pptx",
        slide=1,
        shape_index=table_index,
        start_row=0,
        start_col=0,
        end_row=0,
        end_col=1,
    )
    with pytest.raises(ValueError, match="merged cell"):
        tools["MergeTableCells"](
            path="deck.pptx",
            slide=1,
            shape_index=table_index,
            start_row=0,
            start_col=0,
            end_row=0,
            end_col=2,
        )


def test_merge_pptx_table_cells_rejects_non_table_shape(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    _table_deck(tmp_path, tools)
    title_index = next(
        s["index"]
        for s in tools["ListShapes"](path="deck.pptx", slide=1)["shapes"]
        if not s["is_table"]
    )
    with pytest.raises(ValueError, match="isn't a table"):
        tools["MergeTableCells"](
            path="deck.pptx",
            slide=1,
            shape_index=title_index,
            start_row=0,
            start_col=0,
            end_row=0,
            end_col=1,
        )


def test_edit_pptx_table_cell_echoes_the_written_text(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    table_index = _table_deck(tmp_path, tools)

    result = tools["EditTableCell"](
        path="deck.pptx", slide=1, shape_index=table_index, row=1, col=1, text="CHANGED"
    )

    assert result["text"] == "CHANGED"


def test_edit_pptx_table_cells_writes_every_cell_in_one_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pptx import Presentation
    from pptx.presentation import Presentation as PresentationClass

    saves: list[str] = []
    original_save = PresentationClass.save

    def counting_save(self: PresentationClass, path: str) -> None:
        saves.append(path)
        original_save(self, path)

    tools = _tools_by_name(tmp_path)
    table_index = _table_deck(tmp_path, tools)
    monkeypatch.setattr(PresentationClass, "save", counting_save)
    saves.clear()

    result = tools["EditTableCells"](
        path="deck.pptx",
        slide=1,
        shape_index=table_index,
        edits=(
            '[{"row": 1, "col": 0, "text": "10"}, {"row": 2, "col": 2, "text": "**60**"},'
            ' {"row": 0, "col": 1, "text": "B2"}]'
        ),
    )

    assert result["edited"] == 3
    assert result["cells"] == [
        {"row": 1, "col": 0, "text": "10"},
        {"row": 2, "col": 2, "text": "**60**"},
        {"row": 0, "col": 1, "text": "B2"},
    ]
    assert len(saves) == 1
    prs = Presentation(str(tmp_path / "deck.pptx"))
    table = list(prs.slides[0].shapes)[table_index].table
    assert table.cell(1, 0).text == "10"
    assert table.cell(2, 2).text == "60"
    assert table.cell(0, 1).text == "B2"
    # A cell the call did not name keeps its text.
    assert table.cell(1, 1).text == "2"


def test_edit_pptx_table_cells_bad_entry_leaves_the_file_untouched(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    table_index = _table_deck(tmp_path, tools)
    before = (tmp_path / "deck.pptx").read_bytes()

    with pytest.raises(ValueError, match="out of range"):
        tools["EditTableCells"](
            path="deck.pptx",
            slide=1,
            shape_index=table_index,
            edits='[{"row": 1, "col": 1, "text": "ok"}, {"row": 9, "col": 0, "text": "x"}]',
        )

    assert (tmp_path / "deck.pptx").read_bytes() == before


@pytest.mark.parametrize(
    "edits",
    [
        "not json",
        "{}",
        "[]",
        '"x"',
        "[5]",
        '[{"row": 0, "col": 0}]',
        '[{"row": "0", "col": 0, "text": "x"}]',
        '[{"row": true, "col": 0, "text": "x"}]',
        '[{"row": 0, "col": false, "text": "x"}]',
    ],
)
def test_edit_pptx_table_cells_rejects_malformed_edits(tmp_path: Path, edits: str) -> None:
    tools = _tools_by_name(tmp_path)
    table_index = _table_deck(tmp_path, tools)
    with pytest.raises(ValueError, match="EditTableCells"):
        tools["EditTableCells"](
            path="deck.pptx", slide=1, shape_index=table_index, edits=edits
        )


def test_edit_pptx_table_cells_rejects_a_cell_named_twice(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    table_index = _table_deck(tmp_path, tools)
    with pytest.raises(ValueError, match="named twice"):
        tools["EditTableCells"](
            path="deck.pptx",
            slide=1,
            shape_index=table_index,
            edits='[{"row": 1, "col": 1, "text": "a"}, {"row": 1, "col": 1, "text": "b"}]',
        )


def test_edit_pptx_table_cells_rejects_non_table_shape(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    _table_deck(tmp_path, tools)
    title_index = next(
        s["index"]
        for s in tools["ListShapes"](path="deck.pptx", slide=1)["shapes"]
        if not s["is_table"]
    )
    with pytest.raises(ValueError, match="isn't a table"):
        tools["EditTableCells"](
            path="deck.pptx",
            slide=1,
            shape_index=title_index,
            edits='[{"row": 0, "col": 0, "text": "x"}]',
        )


def _format_cell(tmp_path: Path, table_index: int) -> None:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Pt

    prs = Presentation(str(tmp_path / "deck.pptx"))
    cell = list(prs.slides[0].shapes)[table_index].table.cell(1, 1)
    run = cell.text_frame.paragraphs[0].runs[0]
    run.font.bold = True
    run.font.size = Pt(30)
    run.font.color.rgb = RGBColor(0xC0, 0x10, 0x20)
    prs.save(str(tmp_path / "deck.pptx"))


@pytest.mark.parametrize("batch", [False, True])
def test_a_rewritten_cell_keeps_its_font(tmp_path: Path, batch: bool) -> None:
    from pptx import Presentation
    from pptx.util import Pt

    tools = _tools_by_name(tmp_path)
    table_index = _table_deck(tmp_path, tools)
    _format_cell(tmp_path, table_index)

    if batch:
        tools["EditTableCells"](
            path="deck.pptx",
            slide=1,
            shape_index=table_index,
            edits='[{"row": 1, "col": 1, "text": "new *value*"}]',
        )
    else:
        tools["EditTableCell"](
            path="deck.pptx", slide=1, shape_index=table_index, row=1, col=1, text="new *value*"
        )

    prs = Presentation(str(tmp_path / "deck.pptx"))
    cell = list(prs.slides[0].shapes)[table_index].table.cell(1, 1)
    assert cell.text == "new value"
    runs = cell.text_frame.paragraphs[0].runs
    for run in runs:
        assert run.font.bold is True
        assert run.font.size == Pt(30)
        assert str(run.font.color.rgb) == "C01020"
    assert [run.font.italic for run in runs] == [None, True]


@pytest.mark.parametrize("batch", [False, True])
def test_a_cell_hidden_under_a_merge_is_refused(tmp_path: Path, batch: bool) -> None:
    tools = _tools_by_name(tmp_path)
    table_index = _table_deck(tmp_path, tools)
    tools["MergeTableCells"](
        path="deck.pptx",
        slide=1,
        shape_index=table_index,
        start_row=1,
        start_col=0,
        end_row=1,
        end_col=1,
    )
    before = (tmp_path / "deck.pptx").read_bytes()

    with pytest.raises(ValueError, match="covered by a merged cell"):
        if batch:
            tools["EditTableCells"](
                path="deck.pptx",
                slide=1,
                shape_index=table_index,
                edits='[{"row": 2, "col": 0, "text": "ok"}, {"row": 1, "col": 1, "text": "x"}]',
            )
        else:
            tools["EditTableCell"](
                path="deck.pptx", slide=1, shape_index=table_index, row=1, col=1, text="x"
            )
    assert (tmp_path / "deck.pptx").read_bytes() == before


def test_cell_helpers_keep_the_look_and_refuse_hidden_cells() -> None:
    # Direct on the helpers: the mutation run of table_tools.py picks the tests that import it.
    from pptx import Presentation
    from pptx.util import Inches, Pt

    from coscribe.tools.office.pptx.table_tools import replace_cell_text, table_cell

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    table = slide.shapes.add_table(2, 3, 0, 0, Inches(6), Inches(2)).table
    table.cell(0, 0).text = "old"
    table.cell(0, 0).text_frame.paragraphs[0].runs[0].font.size = Pt(28)
    table.cell(1, 0).merge(table.cell(1, 1))

    replace_cell_text(table_cell(table, 0, 0), "**new** text")
    runs = table.cell(0, 0).text_frame.paragraphs[0].runs
    assert [r.text for r in runs] == ["new", " text"]
    assert [r.font.size for r in runs] == [Pt(28), Pt(28)]
    assert [r.font.bold for r in runs] == [True, None]
    # One rPr per run, and first: a second one, or one after a:t, is invalid DrawingML.
    for run in runs:
        assert [child.tag.rsplit("}", 1)[1] for child in run._r] == ["rPr", "t"]

    # A plain first run sets the look, not a later formatted one.
    cell = table.cell(1, 2)
    cell.text = "Revenue "
    later = cell.text_frame.paragraphs[0].add_run()
    later.text = "2026"
    later.font.bold = True
    replace_cell_text(table_cell(table, 1, 2), "Total")
    assert [r.font.bold for r in cell.text_frame.paragraphs[0].runs] == [None]

    replace_cell_text(table_cell(table, 0, 1), "plain")
    assert table.cell(0, 1).text_frame.paragraphs[0].runs[0].font.size is None

    assert table_cell(table, 1, 0).is_merge_origin
    for row, col in [(2, 0), (0, 3), (-1, 0), (0, -1)]:
        with pytest.raises(ValueError, match="out of range"):
            table_cell(table, row, col)
    with pytest.raises(ValueError, match="covered by a merged cell"):
        table_cell(table, 1, 1)


@pytest.mark.parametrize("batch", [False, True])
def test_a_table_edit_is_checked_against_the_schema_before_it_is_saved(
    tmp_path: Path, batch: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.office.pptx.edit_commit import DeckEdit

    def refuse(edit: DeckEdit, part: object, tool: str) -> None:
        raise ValueError(f"{tool}: not valid OOXML")

    monkeypatch.setattr(DeckEdit, "check_schema", refuse)
    tools = _tools_by_name(tmp_path)
    table_index = _table_deck(tmp_path, tools)
    before = (tmp_path / "deck.pptx").read_bytes()

    with pytest.raises(ValueError, match="EditTableCells?: not valid OOXML"):
        if batch:
            tools["EditTableCells"](
                path="deck.pptx", slide=1, shape_index=table_index,
                edits='[{"row": 1, "col": 1, "text": "x"}]',
            )
        else:
            tools["EditTableCell"](
                path="deck.pptx", slide=1, shape_index=table_index, row=1, col=1, text="x"
            )
    assert (tmp_path / "deck.pptx").read_bytes() == before


def test_a_cell_gets_a_fill_and_keeps_its_text_borders_and_neighbours(tmp_path: Path) -> None:
    from lxml import etree
    from pptx import Presentation

    tools: Any = _tools_by_name(tmp_path)
    index = _table_deck(tmp_path, tools)
    path = tmp_path / "deck.pptx"
    prs = Presentation(path)
    table = list(prs.slides[0].shapes)[index].table
    props = table.cell(1, 0)._tc.get_or_add_tcPr()
    props.set("marL", "12345")
    prs.save(path)

    def cells() -> list[str]:
        saved = list(Presentation(path).slides[0].shapes)[index].table
        return [etree.tostring(cell._tc).decode() for cell in saved.iter_cells()]

    def edit(*edits: dict[str, Any]) -> Any:
        return tools["EditTableCells"](
            path="deck.pptx", slide=1, shape_index=str(index), edits=json.dumps(edits)
        )

    before, wide = cells(), len(table.columns)
    result = edit(
        {"row": 1, "col": 0, "fill_color": "#fff2cc"},
        {"row": 2, "col": 1, "fill_color": "C55A11", "text": "New"},
    )

    assert result["receipt"]["collateral"] == []
    assert result["cells"][0] == {"row": 1, "col": 0, "fill_color": "FFF2CC"}
    after = cells()
    fill = '<a:solidFill><a:srgbClr val="FFF2CC"/></a:solidFill>'
    assert after[wide] == before[wide].replace("<a:noFill/></a:tcPr>", f"{fill}</a:tcPr>")
    assert "C55A11" in after[2 * wide + 1] and ">New<" in after[2 * wide + 1]
    named = {wide, 2 * wide + 1}
    assert [c for i, c in enumerate(after) if i not in named] == [
        c for i, c in enumerate(before) if i not in named
    ]

    saved = path.read_bytes()
    for bad in ({"fill_color": "yellow"}, {"fill_color": ""}, {"fill_color": 5}, {}):
        with pytest.raises(ValueError, match="fill_color"):
            edit({"row": 0, "col": 0, **bad})
    assert path.read_bytes() == saved
