"""Tool wrappers for shapes, formulas, tables, charts, hyperlinks and slide order."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal, Optional

from .toolkit import PresentationToolkit


# The tools are grouped into builders under 100 lines; `build_shapes_tools` merges them in the
# original order, which is the tool-list order the schema snapshot pins.
def _shapes_tools_1(toolkit: PresentationToolkit) -> dict[str, Callable[..., Any]]:
    def delete_pptx_slide(path: str, slide: int) -> dict[str, object]:
        """Remove one slide from an existing PowerPoint (.pptx) file --
        every other slide, and their order, is untouched.

        Args:
            path: path to an existing .pptx already in the workspace
            slide: 1-based slide index to delete
        """
        return toolkit.delete_pptx_slide(path=path, slide=slide)

    def duplicate_pptx_slide(
        path: str,
        slide: int,
        insert_at: Optional[int] = None,  # noqa: UP045
    ) -> dict[str, object]:
        """Duplicate one slide in an existing PowerPoint (.pptx) file --
        every shape, its exact position/size/formatting, and every image
        on the source slide are copied. Speaker notes are not carried
        over to the copy.

        Args:
            path: path to an existing .pptx already in the workspace
            slide: 1-based slide index to duplicate
            insert_at: 1-based position for the new copy. Omit to insert
                it immediately after the source slide.
        """
        return toolkit.duplicate_pptx_slide(path=path, slide=slide, insert_at=insert_at)

    def reorder_pptx_slide(path: str, slide: int, new_position: int) -> dict[str, object]:
        """Move one slide to a new position in an existing PowerPoint
        (.pptx) file -- every slide's own content is untouched, only the
        deck's slide order changes.

        Args:
            path: path to an existing .pptx already in the workspace
            slide: 1-based slide index to move
            new_position: 1-based position to move it to
        """
        return toolkit.reorder_pptx_slide(path=path, slide=slide, new_position=new_position)

    def list_pptx_shapes(
        path: str,
        slide: Optional[int] = None,  # noqa: UP045
        slides: Optional[list[int]] = None,  # noqa: UP045
    ) -> dict[str, object]:
        """List every shape on one or several slides of an existing PowerPoint
        (.pptx) file: index, type, position and size (inches), rotation, a
        short text preview, plain fill color (`"#RRGGBB"` or
        `"theme:ACCENT_1"`), whole-shape hyperlink, and whether it's real
        SmartArt (`is_smartart`). `smartart_text` then lists its nodes' text:
        no tool here edits SmartArt's layout, so to replace it, note the
        text, DeleteShape it and rebuild with shape/icon/table tools.

        Call this before EditShape/DeleteShape (or before editing a table's
        cells) on any slide you haven't already inspected. To make shapes
        look like another one (same size, fill, border, text format), call
        CopyShapeFormat, not a script. `shape_index` takes this list's
        `index`, a group member's `path` ("3/1": member 1 of the group at
        index 3, listed under its `members`) or a `name` only one shape has.

        Args:
            path: the .pptx file to inspect, relative to the workspace root
            slide: 1-based slide number to list shapes on
            slides: several slide numbers in one call, such as [2, 5, 8],
                in place of slide
        """
        wanted = slide if slides is None else slides
        if wanted is None or (slide is not None and slides is not None):
            raise ValueError("Give slide for one slide or slides for several, not both.")
        return toolkit.list_pptx_shapes(path=path, slide=wanted)

    def delete_pptx_shape(path: str, slide: int, shape_index: str) -> dict[str, object]:
        """Remove one shape from an existing slide, in place -- every
        other shape and the rest of the deck are untouched. Works on any
        shape type (a plain autoshape/textbox, a picture, a table, a
        chart, or SmartArt).

        Call ListShapes first to find the right shape_index (this
        is that list's own `index`, 0-based) and confirm you're removing
        the right one -- this can't be undone by this tool. Real
        SmartArt's own node text (from that same list's `smartart_text`)
        is not preserved automatically; note it down before deleting if
        you'll need it to rebuild the idea with other shapes afterward.

        Args:
            path: file to modify, relative to the workspace root
            slide: 1-based slide number the shape is on
            shape_index: ListShapes's index, a member's path, or a name
        """
        return toolkit.delete_pptx_shape(path=path, slide=slide, shape_index=shape_index)

    return {
        "DeleteSlide": delete_pptx_slide,
        "DuplicateSlide": duplicate_pptx_slide,
        "MoveSlide": reorder_pptx_slide,
        "ListShapes": list_pptx_shapes,
        "DeleteShape": delete_pptx_shape,
    }


def _shapes_tools_2(toolkit: PresentationToolkit) -> dict[str, Callable[..., Any]]:
    def edit_pptx_shape(
        path: str,
        slide: int | None = None,
        shape_index: str | None = None,
        left_in: Optional[float] = None,  # noqa: UP045
        top_in: Optional[float] = None,  # noqa: UP045
        width_in: Optional[float] = None,  # noqa: UP045
        height_in: Optional[float] = None,  # noqa: UP045
        rotation: Optional[float] = None,  # noqa: UP045
        fill_color: str = "",
        fill_color_2: str = "",
        gradient_angle: Optional[float] = None,  # noqa: UP045
        text_color: str = "",
        edits: str = "",
    ) -> dict[str, object]:
        """Move, resize, rotate or recolor shapes in an existing PowerPoint deck.
        Use text_color for a title or body placeholder. Text content is preserved.
        Call ListShapes(path, slide) first to confirm shape_index and geometry.
        Use edits for several targets in one save.

        Args:
            path: path to an existing .pptx already in the workspace
            edits: JSON array string for several targets in one save. Each entry
                gives slide and the same edit fields as a single call. Pass only path
                and edits. Any invalid entry cancels the batch. Example:
                [{"slide":1,"shape_index":"0","rotation":45}]
            slide: 1-based slide index the shape is on
            shape_index: ListShapes's index, a member's path, or a name
            left_in: new horizontal position in inches from the slide's
                left edge. Omit to leave unchanged.
            top_in: new vertical position in inches from the slide's top
                edge. Omit to leave unchanged.
            width_in: new width in inches. Omit to leave unchanged.
            height_in: new height in inches. Omit to leave unchanged.
            rotation: new rotation in degrees clockwise (0-360). Omit to
                leave unchanged.
            fill_color: new solid fill color, 6-hex-digit, no '#' (e.g.
                "38BDF8"). Omit to leave the fill unchanged. Only applies
                to a shape that has a fill (not a table/chart). Alone,
                sets a plain solid fill.
            fill_color_2: second gradient stop -- give this alongside
                fill_color for a two-stop linear gradient fill instead of
                solid (fill_color is the first stop). Omit for a solid fill.
            gradient_angle: gradient direction in degrees (0 = left-to-
                right, 90 = top-to-bottom, increasing clockwise). Only
                applies alongside fill_color_2; omit to keep the default
                90-degree top-to-bottom gradient.
            text_color: new color for every run of text already in the
                shape, 6-hex-digit, no '#'. Omit to leave text color
                unchanged. Only applies to a shape with a text frame
                (not a table/chart/picture). This is the tool for "make
                this title/paragraph a different color" -- changing a
                deck's theme accent color (EditThemeColors)
                usually does NOT recolor plain title/body text, since
                that text typically doesn't reference the theme's accent
                color at all.
        """
        return toolkit.edit_pptx_shape(
            path=path,
            slide=slide,
            shape_index=shape_index,
            left_in=left_in,
            top_in=top_in,
            width_in=width_in,
            height_in=height_in,
            rotation=rotation,
            fill_color=fill_color,
            fill_color_2=fill_color_2,
            gradient_angle=gradient_angle,
            text_color=text_color,
            edits=edits,
        )

    def list_slide_options(
        kind: Literal["shapes", "icons", "transitions", "animations"],
    ) -> list[str]:
        """List every name a slide tool accepts, sorted. The same for every file.

        Args:
            kind: "shapes" for AddShape's shape_type (basic shapes, arrows, flowchart
                nodes, callouts), "icons" for AddIcon's icon_name (a curated subset of
                Lucide, https://lucide.dev, ISC license), "transitions" for
                SetTransition's transition (PowerPoint's 48 native effects and 8 aliases),
                "animations" for AddAnimation's animation (PowerPoint's 203 native presets,
                prefixed entrance_/emphasis_/exit_/path_, and 6 short aliases)
        """
        return toolkit.list_slide_options(kind)

    return {
        "EditShape": edit_pptx_shape,
        "ListSlideOptions": list_slide_options,
    }


def _shapes_tools_3(toolkit: PresentationToolkit) -> dict[str, Callable[..., Any]]:
    def add_pptx_shape(
        path: str,
        slide: int,
        shape_type: str,
        left_in: float,
        top_in: float,
        width_in: float,
        height_in: float,
        text: str = "",
        fill_color: str = "",
        line_color: str = "",
    ) -> dict[str, object]:
        """Add a new preset-geometry shape (an arrow, flowchart node,
        callout, or basic shape) onto an existing PowerPoint (.pptx)
        file's slide, at an exact position/size -- for building a
        specific diagram (a process flow of arrows and boxes, a
        comparison of callouts) shape by shape, unlike WritePresentation's own
        icon-list/stat-callout layouts, which position their own shapes
        automatically.

        Call ListSlideOptions("shapes") first to see the available names.

        Args:
            path: path to an existing .pptx already in the workspace
            slide: 1-based slide index to add the shape to
            shape_type: one of ListSlideOptions("shapes")'s names, e.g.
                "RIGHT_ARROW", "FLOWCHART_DECISION", "ROUNDED_RECTANGLE"
            left_in: horizontal position in inches from the slide's left edge
            top_in: vertical position in inches from the slide's top edge
            width_in: shape width in inches
            height_in: shape height in inches
            text: optional text centered inside the shape (markdown
                **bold**/*italic* supported). Omit for no text.
            fill_color: optional solid fill color, 6-hex-digit, no '#'
                (e.g. "38BDF8"). Omit to keep the shape's default theme fill.
            line_color: optional outline color, 6-hex-digit, no '#'. Omit
                to keep the shape's default theme outline.
        """
        return toolkit.add_pptx_shape(
            path=path,
            slide=slide,
            shape_type=shape_type,
            left_in=left_in,
            top_in=top_in,
            width_in=width_in,
            height_in=height_in,
            text=text,
            fill_color=fill_color,
            line_color=line_color,
        )

    return {
        "AddShape": add_pptx_shape,
    }


def _shapes_tools_4(toolkit: PresentationToolkit) -> dict[str, Callable[..., Any]]:
    def add_pptx_formula(
        path: str,
        slide: int,
        latex: str,
        left_in: float,
        top_in: float,
        width_in: float,
        height_in: float,
        display: bool = True,
    ) -> dict[str, object]:
        """Add a real, natively-editable PowerPoint equation (the same
        Office Math object PowerPoint's own Insert > Equation creates)
        onto an existing PowerPoint (.pptx) file's slide, at an exact
        position/size -- for actual mathematical notation (fractions,
        roots, summations, matrices), not a text approximation typed
        with Unicode characters. Always creates a fresh text box
        containing exactly one formula, the same "new object at a
        position" shape as AddShape.

        `latex` is the documented Microsoft 365 LaTeX equation syntax --
        the same input PowerPoint's own equation editor accepts when you
        type LaTeX and press space. Unsupported/malformed LaTeX raises a
        clear error rather than a silent best-effort guess.

        Args:
            path: path to an existing .pptx already in the workspace
            slide: 1-based slide index to add the equation to
            latex: the LaTeX source for the equation, e.g.
                "\\frac{-b \\pm \\sqrt{b^2-4ac}}{2a}"
            left_in: horizontal position in inches from the slide's left edge
            top_in: vertical position in inches from the slide's top edge
            width_in: text box width in inches
            height_in: text box height in inches
            display: True (default) for a centered, standalone block
                equation; False for a smaller inline-sized expression.
        """
        return toolkit.add_pptx_formula(
            path=path,
            slide=slide,
            latex=latex,
            left_in=left_in,
            top_in=top_in,
            width_in=width_in,
            height_in=height_in,
            display=display,
        )

    def edit_pptx_table_cell(
        path: str, slide: int, shape_index: str, row: int, col: int, text: str
    ) -> dict[str, object]:
        """Replace one cell's text in an existing table on an existing
        PowerPoint (.pptx) file's slide, without touching any other cell
        or shape -- the tool for correcting/updating one value in an
        already-built table (a real uploaded template's table, or one
        coscribe already generated) instead of rebuilding the whole
        slide.

        Call ListShapes(path, slide) first to find the table's
        shape_index and its table_dimensions (rows/cols) -- row/col here
        are 0-based and must be within those dimensions. For several
        cells at once use EditTableCells (one call, one save).

        The result echoes the cell's new `text`, so no re-read is needed
        to confirm the write.

        Args:
            path: path to an existing .pptx already in the workspace
            slide: 1-based slide index the table is on
            shape_index: ListShapes's index, a member's path, or a name
            row: 0-based row index of the cell to change
            col: 0-based column index of the cell to change
            text: new text for the cell, completely replacing its
                existing content
        """
        return toolkit.edit_pptx_table_cell(
            path=path, slide=slide, shape_index=shape_index, row=row, col=col, text=text
        )

    return {
        "AddFormula": add_pptx_formula,
        "EditTableCell": edit_pptx_table_cell,
    }


def _shapes_tools_5(toolkit: PresentationToolkit) -> dict[str, Callable[..., Any]]:
    def merge_pptx_table_cells(
        path: str,
        slide: int,
        shape_index: str,
        start_row: int,
        start_col: int,
        end_row: int,
        end_col: int,
    ) -> dict[str, object]:
        """Merge a rectangular range of cells into one, in an existing
        table on an existing PowerPoint (.pptx) file's slide -- e.g. for
        a spanning header cell over several columns. Every merged-away
        cell's existing text is kept, appended as an extra paragraph
        into the resulting cell -- not discarded, so clear an unwanted
        cell's text with EditTableCell first if you don't want it
        in the merged result.

        Call ListShapes(path, slide) first to find the table's
        shape_index and table_dimensions. Raises if the range already
        contains a merged cell.

        Args:
            path: path to an existing .pptx already in the workspace
            slide: 1-based slide index the table is on
            shape_index: ListShapes's index, a member's path, or a name
            start_row: 0-based row index of one corner of the range
            start_col: 0-based column index of one corner of the range
            end_row: 0-based row index of the opposite corner
            end_col: 0-based column index of the opposite corner
        """
        return toolkit.merge_pptx_table_cells(
            path=path,
            slide=slide,
            shape_index=shape_index,
            start_row=start_row,
            start_col=start_col,
            end_row=end_row,
            end_col=end_col,
        )

    def add_pptx_chart(
        path: str, slide: int, chart_type: str, data: str, title: str = ""
    ) -> dict[str, object]:
        """Add a chart to an existing slide in a PowerPoint (.pptx) file.

        `data` is a pipe-table (a markdown table): the
        first column is the category axis, every other column is its own
        data series named from that column's header cell, e.g.:

            | Quarter | Revenue | Profit |
            | --- | --- | --- |
            | Q1 | 100 | 20 |
            | Q2 | 120 | 25 |

        `chart_type` is `"bar"`, `"line"`, or `"pie"` -- a pie chart takes
        exactly one data column (a second series has no meaningful
        rendering as pie slices).

        The response's `preview_path` (when the file can be drawn) names
        a rendered thumbnail of the slide the user can see in the chat UI --
        not something to fetch or parse yourself.

        Args:
            path: file to modify, relative to the workspace root
            slide: 1-based slide number to add the chart to
            chart_type: "bar", "line", or "pie"
            data: pipe-table rows as described above
            title: optional chart title
        """
        return toolkit.add_pptx_chart(
            path=path, slide=slide, chart_type=chart_type, data=data, title=title
        )

    return {
        "MergeTableCells": merge_pptx_table_cells,
        "AddSlideChart": add_pptx_chart,
    }


def _shapes_tools_6(toolkit: PresentationToolkit) -> dict[str, Callable[..., Any]]:
    def add_pptx_hyperlink(
        path: str,
        slide: int,
        shape_index: str,
        url: str,
        text: Optional[str] = None,  # noqa: UP045
    ) -> dict[str, object]:
        """Add a clickable hyperlink to an external URL, either on a
        specific run of text or on a whole shape.

        Call `ListShapes` first to find `shape_index` (this is
        that list's own `index`, 0-based in on-slide order) and to see
        each shape's current `hyperlink` (None if it has none).

        If `text` is omitted, the *whole shape* becomes clickable (its
        `click_action` -- works on any shape: a picture, an icon, an
        autoshape, a table). If `text` is given, it must exactly match
        one whole text run's text within that shape's text frame (e.g.
        one word or phrase that has its own distinct formatting, or an
        entire short paragraph if it's all one run) -- the hyperlink is
        added to just that run, not the rest of the shape's text.
        Raises, listing the shape's actual run texts, if no run matches
        exactly; hyperlinking part of a run (a substring within it)
        isn't supported.

        `url` is either an external destination -- must start with
        "http://", "https://", "mailto:", or "ftp://" -- or `"#slide-N"`
        (1-based) to make this an *internal* "jump to slide N" navigation
        link instead, PowerPoint's own real click-action for this (not a
        generic external link to some internal address).

        This is pure `python-pptx` public API (`Run.hyperlink`/
        `Shape.click_action.hyperlink` for external URLs,
        `Shape.click_action.target_slide` for slide jumps), no
        hand-written XML.

        Args:
            path: file to modify, relative to the workspace root
            slide: 1-based slide number the shape is on
            shape_index: ListShapes's index, a member's path, or a name
            url: destination URL (e.g. "https://example.com") or
                "#slide-N" to jump to slide N within this presentation
            text: exact text of one run to hyperlink; omit to hyperlink
                the whole shape instead
        """
        return toolkit.add_pptx_hyperlink(
            path=path, slide=slide, shape_index=shape_index, url=url, text=text
        )

    return {
        "AddLink": add_pptx_hyperlink,
    }


def _shapes_tools_7(toolkit: PresentationToolkit) -> dict[str, Callable[..., Any]]:
    def match_pptx_shape_format(
        path: str, slide: int, source: str, targets: list[str], parts: list[str] | None = None
    ) -> dict[str, object]:
        """Make shapes look like another shape on the same slide, as PowerPoint's Format
        Painter does: the targets take the source's size, outline shape (a rounded rectangle
        with its corner radius, say), fill, line and text format (font, size, bold, colour,
        alignment, margins and vertical anchoring). Their text, position and everything else on
        the slide stay as they are. Use it when a person asks for boxes or text to match
        another one, rather than a script.

        Args:
            path: the .pptx file to edit, relative to the workspace root
            slide: 1-based slide number holding all the shapes
            source: the shape to copy from, as `ListShapes` names it (its index, a
                group member's path such as "3/1", or a name only one shape has)
            targets: the shapes to change, named the same way
            parts: which of "size", "shape", "fill", "line" and "text" to copy; all when
                omitted. A request to match a box's size and format means all of them, fill
                and border included; name parts only when the person limits it ("just the
                font").
        """
        return toolkit.match_pptx_shape_format(
            path=path, slide=slide, source=source, targets=targets, parts=parts
        )

    return {"CopyShapeFormat": match_pptx_shape_format}


def _shapes_tools_8(toolkit: PresentationToolkit) -> dict[str, Callable[..., Any]]:
    def edit_pptx_table_cells(
        path: str, slide: int, shape_index: str, edits: str
    ) -> dict[str, object]:
        """Change text or fill of several cells of one existing table on an existing
        PowerPoint (.pptx) file's slide in a single call and a single
        save -- the tool for updating many values of an already-built
        table at once (a real uploaded template's table, or one coscribe
        already generated), instead of one EditTableCell call per cell.
        Every other cell and shape is untouched.

        Call ListShapes(path, slide) first to find the table's
        shape_index and its table_dimensions (rows/cols) -- row/col are
        0-based and must be within those dimensions. Every entry is
        checked before any cell is written, so one bad entry leaves the
        file unchanged; naming the same cell twice in one call is
        refused. Each cell keeps its font (face, size, colour, bold); a
        cell hidden under a merged cell is refused -- write its merged
        cell's top-left cell.

        The result echoes every written cell's row, col and text, so no
        re-read is needed to confirm the writes.

        Args:
            path: path to an existing .pptx already in the workspace
            slide: 1-based slide index the table is on
            shape_index: ListShapes's index, a member's path, or a name
            edits: JSON array of {"row": 0-based row, "col": 0-based
                column} objects with "text", "fill_color" (6 hex digits) or
                both, e.g. [{"row": 1, "col": 2, "text": "42"},
                {"row": 2, "col": 0, "fill_color": "FFF2CC"}]
        """
        return toolkit.edit_pptx_table_cells(
            path=path, slide=slide, shape_index=shape_index, edits=edits
        )

    return {"EditTableCells": edit_pptx_table_cells}


def build_shapes_tools(toolkit: PresentationToolkit) -> dict[str, Callable[..., Any]]:
    return {
        **_shapes_tools_1(toolkit),
        **_shapes_tools_2(toolkit),
        **_shapes_tools_3(toolkit),
        **_shapes_tools_4(toolkit),
        **_shapes_tools_5(toolkit),
        **_shapes_tools_6(toolkit),
        **_shapes_tools_7(toolkit),
        **_shapes_tools_8(toolkit),
    }
