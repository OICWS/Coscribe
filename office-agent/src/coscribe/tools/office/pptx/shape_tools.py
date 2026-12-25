"""Toolkit methods for shapes, formulas, tables, charts, hyperlinks and slide order."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from coscribe_pptx.appearance import (
    set_fill,
    set_gradient,
    set_link,
    set_text_colour,
    uncoloured_objects,
)
from coscribe_pptx.references import remove_shape
from coscribe_pptx.slide_removal import remove_slides
from coscribe_pptx.theme import (
    THEME_HEX_RE,
    read_scheme_color,
)
from coscribe_pptx.transitions import (
    mark_mce_ignorable,
)
from coscribe_pptx.xmlns import (
    A14_NS,
)

from ..._chart_data import CHART_TYPES, parse_chart_table
from ..._file_locks import locked_by_path
from ..._pptx_shapes import describe_members, inherits_frame, set_slide_box, slide_box, walk
from ..._thumbnail import render_thumbnail
from . import slide_builders as sb
from . import toolkit_helpers as th
from .qa import (
    shape_bbox,
)
from .shape_description import describe_shape as _describe_shape
from .shape_description import emu_to_inches
from .slide_layouts import MARGIN_FRACTION, content_area
from .template_slides import duplicate_slide_part
from .toolkit_base import ToolkitBase

if TYPE_CHECKING:
    from .edit_commit import DeckEdit


def _bind_shape_fields(
    edit: DeckEdit,
    slide: int,
    shape: Any,
    geometry: tuple[float | None, ...],
    rotation: float | None,
    fill_color: str,
    text_color: str,
) -> None:
    shape_id = shape.shape_id
    fields = ("left", "top", "width", "height", "rotation")
    for field, value in zip(fields, (*geometry, rotation), strict=True):
        if value is not None:
            edit.scope.request(slide, shape_id, field)
    if inherits_frame(shape) and any(v is not None for v in geometry):
        edit.scope.frames(slide, shape_id)
    if fill_color:
        edit.scope.request(slide, shape_id, "fill")
    if text_color:
        edit.scope.request(slide, shape_id, "text_color")


def _link_holder(shape: Any) -> Any:
    return shape._element.xpath("./*/p:cNvPr")[0]


def _complete_chart(chart: Any, legend: bool) -> None:
    """What python-pptx leaves out or gets wrong in a chart that it adds."""
    from pptx.chart.plot import BarPlot
    from pptx.enum.chart import XL_LEGEND_POSITION

    for number in chart._chartSpace.xpath(".//c:axId | .//c:crossAx"):
        # A bar chart gets negative axis numbers, against the schema.
        number.set("val", number.get("val").lstrip("-"))
    for plot in chart.plots:
        if isinstance(plot, BarPlot):
            for bars in plot.series:
                # PowerPoint draws a negative bar white when the file doesn't say.
                bars._element.get_or_add_invertIfNegative().val = False
    for labels in chart._chartSpace.xpath(".//c:catAx/c:tickLblPos"):
        # Next to the axis, a category's name stands on its negative bar.
        labels.set("val", "low")
    if legend:
        # Nothing else says which colour is which series, or which slice of a pie.
        key = chart._chartSpace.chart.get_or_add_legend()
        key.get_or_add_legendPos().val = XL_LEGEND_POSITION.BOTTOM
        key.get_or_add_overlay().val = False


class ShapeToolsMixin(ToolkitBase):
    @locked_by_path
    def list_pptx_shapes(self, path: str, slide: int) -> dict[str, object]:
        """Structured inventory of every shape on one slide of an
        existing .pptx -- index, type, position/size, rotation, a short
        text preview, and fill color if it's a plain solid fill. Call
        this before `EditShape` (or any table-editing tool) on a
        slide you haven't inspected yet: `shape_index` there is this
        list's own `index`, and guessing it blind on a slide with
        several shapes is exactly the failure mode this tool exists to
        avoid.

        `slide_width_in`/`slide_height_in` are the whole deck's own
        canvas size (every slide in one .pptx shares one size) -- besides
        being useful context for reasoning about layout, this is also
        what web/app.py's GET /api/pptx-shapes (the click-to-target-a-
        shape preview feature) uses to turn each shape's inch-based
        bbox into an on-screen percentage overlay, independent of
        whatever pixel size the rendered preview image happens to be."""
        from pptx import Presentation

        file_path = self._check_readable(path)
        prs = Presentation(str(file_path))
        slide_count = len(prs.slides)
        if not 1 <= slide <= slide_count:
            raise ValueError(f"Slide {slide} out of range: deck has {slide_count} slides")
        target_slide = prs.slides[slide - 1]
        from pptx.enum.shapes import MSO_SHAPE_TYPE

        shapes = [_describe_shape(index, shape) for index, shape in enumerate(target_slide.shapes)]
        for info, shape in zip(shapes, target_slide.shapes, strict=True):
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                info["members"] = describe_members(shape, str(info["index"]), _describe_shape)
        return {
            "slide": slide,
            "shape_count": len(shapes),
            "shapes": shapes,
            "slide_width_in": emu_to_inches(prs.slide_width),
            "slide_height_in": emu_to_inches(prs.slide_height),
        }

    @locked_by_path
    def edit_pptx_shape(
        self,
        path: str,
        slide: int | None = None,
        shape_index: int | str | None = None,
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
        single = None
        values = (
            slide,
            shape_index,
            left_in,
            top_in,
            width_in,
            height_in,
            rotation,
            gradient_angle,
        )
        if any(v is not None for v in values) or fill_color or fill_color_2 or text_color:
            if slide is None or shape_index is None:
                raise ValueError("EditShape requires slide and shape_index for a single edit.")
            single = dict(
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
            )
        _, _, result = self._edit_targets(path, edits, self._change_shape, single)
        return result

    def _change_shape(
        self,
        edit: Any,
        path: str,
        /,
        *,
        slide: int,
        shape_index: int | str,
        left_in: float | None = None,
        top_in: float | None = None,
        width_in: float | None = None,
        height_in: float | None = None,
        rotation: float | None = None,
        fill_color: str = "",
        fill_color_2: str = "",
        gradient_angle: float | None = None,
        text_color: str = "",
    ) -> dict[str, object]:
        from pptx.util import Emu, Inches

        if fill_color_2 and not fill_color:
            raise ValueError(
                "EditShape: fill_color_2 needs fill_color too -- fill_color "
                "is the gradient's first stop, fill_color_2 its second."
            )
        if gradient_angle is not None and not fill_color_2:
            raise ValueError(
                "EditShape: gradient_angle only applies alongside a "
                "two-color gradient fill -- pass fill_color_2 too."
            )
        geometry = (left_in, top_in, width_in, height_in)
        if all(v is None for v in (*geometry, rotation)) and not (fill_color or text_color):
            raise ValueError(
                "EditShape needs at least one property to change (position, "
                "size, rotation, fill_color, or text_color)."
            )
        for key, color in (
            ("fill_color", fill_color),
            ("fill_color_2", fill_color_2),
            ("text_color", text_color),
        ):
            if color and not THEME_HEX_RE.match(color):
                raise ValueError(
                    f"{key} {color!r} must be a 6-hex-digit color (no '#'), e.g. '38BDF8'."
                )
        target_slide = self._slide_in(edit.prs, slide)
        shape = th.get_shape_at_index(target_slide, slide, shape_index)
        _bind_shape_fields(edit, slide, shape, geometry, rotation, fill_color, text_color)
        set_slide_box(
            shape,
            *(
                None if v is None or round(v, 2) == emu_to_inches(now) == v else Inches(v)
                for v, now in zip(geometry, slide_box(shape), strict=True)
            ),
        )
        keys = ("left_in", "top_in", "width_in", "height_in")
        written: dict[str, object] = {
            key: Emu(value).inches
            for key, given, value in zip(keys, geometry, slide_box(shape), strict=True)
            if given is not None
        }
        if rotation is not None:
            shape.rotation = rotation
            written["rotation"] = shape.rotation
        if fill_color:
            if not hasattr(type(shape), "fill"):
                raise ValueError(
                    f"Shape {shape_index} on slide {slide} ({shape.shape_type}) has no "
                    f"fill to set -- fill_color only applies to a shape with a fill "
                    f"(not a table/chart)."
                )
            if fill_color_2:
                turned = gradient_angle if gradient_angle is not None else 90.0
                # DrawingML counts clockwise, python-pptx and ListShapes the other way round.
                set_gradient(shape, fill_color, fill_color_2, round((360.0 - turned) * 60000))
                written["fill_color_2"] = fill_color_2.upper()
                written["gradient_angle"] = shape.fill.gradient_angle
            else:
                set_fill(shape, fill_color)
            written["fill_color"] = fill_color.upper()
        if text_color:
            if not shape.has_text_frame:
                raise ValueError(
                    f"Shape {shape_index} on slide {slide} ({shape.shape_type}) has no "
                    f"text to color -- text_color only applies to a shape with a text "
                    f"frame (not a table/chart/picture)."
                )
            set_text_colour(shape, text_color)
            if shape._element.xpath("./p:txBody/a:p/a:r | ./p:txBody/a:p/a:fld"):
                written["text_color"] = text_color.upper()
            if left_out := uncoloured_objects(shape):
                written["text_color_left_out"] = f"{left_out} equation(s) or other object(s)"
        return {
            "slide": slide,
            "shape_index": shape_index,
            "shape": _describe_shape(shape_index, shape),
            "written": written,
        }

    @locked_by_path
    def delete_pptx_shape(self, path: str, slide: int, shape_index: int | str) -> dict[str, object]:
        edit, file_path, target_slide = self._edit_slide(path, slide)
        shape = th.get_shape_at_index(target_slide, slide, shape_index)
        edit.scope.request(slide, shape.shape_id, "delete")
        names = {s.shape_id: s.name for _, s in walk(target_slide.shapes)}
        removed = remove_shape(target_slide._element, shape._element)  # noqa: SLF001
        edit.check_schema(target_slide.part, "DeleteShape")
        edit.scope.removes(slide, removed)
        result: dict[str, object] = {
            **edit.commit(edit.files),
            "path": self._scope.relative(file_path),
            "slide": slide,
            "shape_index": shape_index,
        }
        if removed.connectors:
            result["released_connectors"] = [names[number] for number in removed.connectors]
        if removed.animations:
            result["removed_animations"] = removed.animations
        return result

    def list_pptx_shape_types(self) -> list[str]:
        """Every `shape_type` name `AddShape` accepts, sorted -- a
        curated subset of python-pptx's full MSO_SHAPE enum (basic
        shapes, arrows, flowchart nodes, callouts). No path/slide
        argument: this is a static list, the same regardless of which
        file or slide you're working on."""
        return sorted(th.SHAPE_TYPES)

    @locked_by_path
    def add_pptx_shape(
        self,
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
        callout, or basic shape -- call `ListSlideOptions("shapes")` for
        the full curated set) onto an existing slide, at the exact
        position/size you give -- unlike WritePresentation's own icon-list/
        stat-callout layouts, which position their own shapes
        automatically, this is for building a specific diagram (a
        process flow of arrows and boxes, a comparison of callouts)
        shape by shape. `text`, if given, is centered inside the shape
        (markdown `**bold**`/`*italic*` supported, same as every other
        text tool in this file). `fill_color`/`line_color` are
        6-hex-digit colors (no '#'); omit either to keep the shape's own
        default theme styling. Returns the new shape's own
        `shape_index` -- pass it straight to `EditShape`/
        `AddLink`/`DeleteShape` to keep working on it."""
        from pptx.dml.color import RGBColor
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
        from pptx.util import Inches

        if shape_type not in th.SHAPE_TYPES:
            raise ValueError(
                f"Unknown shape_type {shape_type!r} -- call ListSlideOptions('shapes') "
                f"to see the available names."
            )
        if fill_color and not THEME_HEX_RE.match(fill_color):
            raise ValueError(
                f"fill_color {fill_color!r} must be a 6-hex-digit color (no '#'), e.g. '38BDF8'."
            )
        if line_color and not THEME_HEX_RE.match(line_color):
            raise ValueError(
                f"line_color {line_color!r} must be a 6-hex-digit color (no '#'), e.g. '38BDF8'."
            )
        edit, file_path, target_slide = self._edit_slide(path, slide)
        shape = target_slide.shapes.add_shape(
            getattr(MSO_SHAPE, shape_type),
            Inches(left_in),
            Inches(top_in),
            Inches(width_in),
            Inches(height_in),
        )
        if text:
            text_frame = shape.text_frame
            text_frame.word_wrap = True
            text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
            paragraph = text_frame.paragraphs[0]
            paragraph.alignment = PP_ALIGN.CENTER
            sb.add_inline_runs(paragraph, text)
        if fill_color:
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor.from_string(fill_color)  # type: ignore[no-untyped-call]
        if line_color:
            shape.line.color.rgb = RGBColor.from_string(line_color)  # type: ignore[no-untyped-call]
        shape_index = len(target_slide.shapes) - 1
        edit.scope.request(slide, shape.shape_id, "shape")
        result = edit.commit(edit.files)

        state_dir = Path(self._state_dir) if self._state_dir is not None else None
        preview_path, preview_skipped_reason = render_thumbnail(file_path, state_dir)
        return {
            **result,
            "path": self._scope.relative(file_path),
            "slide": slide,
            "shape_type": shape_type,
            "shape_index": shape_index,
            "preview_path": preview_path,
            "preview_skipped_reason": preview_skipped_reason,
        }

    @locked_by_path
    def add_pptx_formula(
        self,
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
        onto an existing slide, at the exact position/size you give --
        for actual mathematical notation (fractions, roots, summations,
        matrices), not a text approximation typed with Unicode
        characters. Always creates a fresh text box containing exactly
        one formula, the same "new object at a position" shape as
        AddShape above -- for a formula that belongs alongside
        other text in an existing paragraph, this isn't that (v1 scope).

        `latex` is the documented Microsoft 365 LaTeX equation syntax --
        the same input PowerPoint's own equation editor accepts when you
        type LaTeX and press space, e.g.
        r"\\frac{-b \\pm \\sqrt{b^2-4ac}}{2a}". Unsupported/malformed LaTeX
        raises ValueError with the real compiler error, not a silent
        best-effort guess.

        Args:
            path: path to an existing .pptx already in the workspace
            slide: 1-based slide index to add the equation to
            latex: the LaTeX source for the equation
            left_in: horizontal position in inches from the slide's left edge
            top_in: vertical position in inches from the slide's top edge
            width_in: text box width in inches
            height_in: text box height in inches
            display: True (default) for a centered, standalone block
                equation; False for a smaller inline-sized expression.
        """
        from coscribe_pptx.formula import (
            FormulaCompileError,
            compile_latex_to_inline_omml,
            compile_latex_to_omml,
        )
        from lxml import etree
        from pptx.util import Inches

        try:
            omml_xml = (
                compile_latex_to_omml(latex) if display else compile_latex_to_inline_omml(latex)
            )
        except FormulaCompileError as exc:
            raise ValueError(f"Could not compile LaTeX formula {latex!r}: {exc}") from exc

        edit, file_path, target_slide = self._edit_slide(path, slide)
        shape = target_slide.shapes.add_textbox(
            Inches(left_in), Inches(top_in), Inches(width_in), Inches(height_in)
        )
        paragraph = shape.text_frame.paragraphs[0]
        p_element = paragraph._p  # noqa: SLF001
        # `<a14:m>` wrapping `<m:oMathPara>`/`<m:oMath>` -- the exact shape
        # hugohe3/ppt-master's own documented contract uses (see A14_NS's
        # comment above). A fresh text box's first paragraph has no runs
        # yet, so this is simply appended as the paragraph's sole content.
        math_root = etree.fromstring(omml_xml.encode("utf-8"))
        a14_wrapper = etree.SubElement(p_element, f"{{{A14_NS}}}m", nsmap={"a14": A14_NS})
        a14_wrapper.append(math_root)

        edit.scope.formula(slide, shape.shape_id)
        mark_mce_ignorable(target_slide.element, "a14")
        edit.check_schema(target_slide.part, "AddFormula")
        result = edit.commit(edit.files)

        shape_index = len(target_slide.shapes) - 1
        state_dir = Path(self._state_dir) if self._state_dir is not None else None
        preview_path, preview_skipped_reason = render_thumbnail(file_path, state_dir)
        return {
            **result,
            "path": self._scope.relative(file_path),
            "slide": slide,
            "shape_index": shape_index,
            "display": display,
            "preview_path": preview_path,
            "preview_skipped_reason": preview_skipped_reason,
        }

    @locked_by_path
    def merge_pptx_table_cells(
        self,
        path: str,
        slide: int,
        shape_index: int | str,
        start_row: int,
        start_col: int,
        end_row: int,
        end_col: int,
    ) -> dict[str, object]:
        """Merge a rectangular range of cells in an existing table into
        one, on any already-existing .pptx -- (start_row, start_col) and
        (end_row, end_col) are opposite corners of the range (either
        diagonal, either order), 0-based. Every merged-away cell's
        existing text is kept, appended into the resulting cell as an
        extra paragraph (python-pptx's own merge behavior, verified
        live) -- not discarded, so clear an unwanted cell's text with
        `EditTableCell` first if that's not wanted in the merged
        result. Call `ListShapes` first to find the table's
        `shape_index` and `table_dimensions`. Raises if the range
        already contains a
        merged cell."""
        edit, file_path, target_slide = self._edit_slide(path, slide)
        shape = th.get_table_shape(target_slide, slide, shape_index)
        table = shape.table
        n_rows, n_cols = len(table.rows), len(table.columns)
        for row, col, label in (
            (start_row, start_col, "start_row/start_col"),
            (end_row, end_col, "end_row/end_col"),
        ):
            if not 0 <= row < n_rows or not 0 <= col < n_cols:
                raise ValueError(
                    f"{label} (row={row}, col={col}) out of range: table has "
                    f"{n_rows} row(s) x {n_cols} column(s) -- call ListShapes "
                    f"first to confirm table_dimensions."
                )
        edit.scope.request(slide, shape.shape_id, "shape")
        table.cell(start_row, start_col).merge(table.cell(end_row, end_col))
        result = edit.commit(edit.files)

        return {
            **result,
            "path": self._scope.relative(file_path),
            "slide": slide,
            "shape_index": shape_index,
            "merged_range": {
                "start_row": start_row,
                "start_col": start_col,
                "end_row": end_row,
                "end_col": end_col,
            },
        }

    @locked_by_path
    def delete_pptx_slide(self, path: str, slide: int) -> dict[str, object]:
        """Remove one slide from an existing .pptx, in place -- every
        other slide, and their own order, is untouched, but for the links
        that opened it, which `remove_slides` takes off."""
        edit, file_path, _target_slide = self._edit_slide(path, slide)
        prs = edit.prs
        edit.scope.slide_list()
        edit.scope.slide_names()
        with edit.related_parts(prs.part):
            retired = remove_slides(prs, [slide - 1])
        edit.retired_slides(retired)
        result = edit.commit(edit.files)

        return {
            **result,
            "path": self._scope.relative(file_path),
            "deleted_slide": slide,
            "slide_count": len(prs.slides),
        }

    @locked_by_path
    def duplicate_pptx_slide(
        self,
        path: str,
        slide: int,
        insert_at: Optional[int] = None,  # noqa: UP045
    ) -> dict[str, object]:
        """Duplicate one slide in an existing .pptx, in place -- every
        shape, its exact position/size/formatting, and every image the
        source slide has are copied. Speaker notes are not (see
        `duplicate_slide_part`'s docstring). Defaults to inserting the
        copy immediately after the source; pass `insert_at` (1-based) to
        place it elsewhere instead."""
        edit, file_path, source_slide = self._edit_slide(path, slide)
        prs = edit.prs
        edit.scope.slide_list()
        slide_count = len(prs.slides)
        target_position = insert_at if insert_at is not None else slide + 1
        if not 1 <= target_position <= slide_count + 1:
            raise ValueError(
                f"insert_at {target_position} out of range: deck has {slide_count} "
                f"slide(s), valid positions are 1 to {slide_count + 1}."
            )
        with edit.related_parts(prs.part):
            new_rid = duplicate_slide_part(prs, source_slide)
        sld_id_lst = prs.slides._sldIdLst  # noqa: SLF001
        new_sld_id = sld_id_lst.add_sldId(new_rid)
        sld_id_lst.remove(new_sld_id)
        sld_id_lst.insert(target_position - 1, new_sld_id)
        result = edit.commit(edit.files)

        return {
            **result,
            "path": self._scope.relative(file_path),
            "source_slide": slide,
            "new_slide": target_position,
            "slide_count": len(prs.slides),
        }

    @locked_by_path
    def reorder_pptx_slide(self, path: str, slide: int, new_position: int) -> dict[str, object]:
        """Move one slide to a new 1-based position in an existing
        .pptx, in place -- every slide's own content is untouched, only
        the deck's slide order changes."""
        edit, file_path, _target_slide = self._edit_slide(path, slide)
        prs = edit.prs
        edit.scope.slide_list()
        slide_count = len(prs.slides)
        if not 1 <= new_position <= slide_count:
            raise ValueError(
                f"new_position {new_position} out of range: deck has {slide_count} slide(s)."
            )
        sld_id_lst = prs.slides._sldIdLst  # noqa: SLF001
        sld_id_element = list(sld_id_lst)[slide - 1]
        sld_id_lst.remove(sld_id_element)
        sld_id_lst.insert(new_position - 1, sld_id_element)
        result = edit.commit(edit.files)

        return {
            **result,
            "path": self._scope.relative(file_path),
            "old_position": slide,
            "new_position": new_position,
        }

    @locked_by_path
    def add_pptx_chart(
        self, path: str, slide: int, chart_type: str, data: str, title: str = ""
    ) -> dict[str, object]:
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE
        from pptx.opc.constants import RELATIONSHIP_TYPE as RT

        if chart_type not in CHART_TYPES:
            raise ValueError(
                f"Unknown chart_type {chart_type!r}. Use one of: {', '.join(sorted(CHART_TYPES))}"
            )
        categories, series = parse_chart_table(data, "AddSlideChart")
        if chart_type == "pie" and len(series) > 1:
            raise ValueError("pie charts take exactly one data column plus the category column")

        edit, file_path, target_slide = self._edit_slide(path, slide)

        # python-pptx's chart_data submodule ships no return-type annotations
        # on these two methods (unlike the rest of the library, which does),
        # so strict mode sees them as untyped calls -- confirmed there's no
        # types-python-pptx package on PyPI to fill the gap.
        chart_data = CategoryChartData()  # type: ignore[no-untyped-call]
        chart_data.categories = categories
        for name, values in series.items():
            chart_data.add_series(name, values)  # type: ignore[no-untyped-call]

        chart_xl_type = {
            "bar": XL_CHART_TYPE.COLUMN_CLUSTERED,
            "line": XL_CHART_TYPE.LINE,
            "pie": XL_CHART_TYPE.PIE,
        }[chart_type]

        # A fixed box overlaps existing captions and ignores custom slide sizes.
        prs = edit.prs
        left, top, width, height = content_area(prs, target_slide)
        slide_height = prs.slide_height or 6858000
        body_placeholder = sb.find_body_placeholder(target_slide)
        if (
            body_placeholder is not None
            and body_placeholder.has_text_frame
            and body_placeholder.text_frame.text.strip()
        ):
            body_bbox = shape_bbox(body_placeholder)
            if body_bbox is not None:
                b_left, b_top, b_width, b_height = body_bbox
                # The stock body box reserves space for an entire list. Estimate a
                # short caption by paragraph so the chart still fits below it.
                paragraph_count = max(len(body_placeholder.text_frame.paragraphs), 1)
                per_paragraph_height = int(slide_height * 0.06)
                intro_height = min(b_height, per_paragraph_height * paragraph_count)
                # Setting only height on an inherited placeholder creates a local
                # transform with zero width. Only its four extents may change.
                for field in ("left", "top", "width", "height"):
                    edit.scope.consequences.add(
                        f"{field} slide {slide} shape {body_placeholder.shape_id}"
                    )
                body_placeholder.left = b_left
                body_placeholder.top = b_top
                body_placeholder.width = b_width
                body_placeholder.height = intro_height
                if body_placeholder.width <= 0 or body_placeholder.height <= 0:
                    raise ValueError(
                        "internal error: body placeholder ended up with a "
                        f"non-positive size (width={body_placeholder.width}, "
                        f"height={body_placeholder.height}) while making room "
                        "for the chart -- this is a bug in AddSlideChart, not "
                        "the caller's input."
                    )
                gap = int(slide_height * 0.03)
                new_top = b_top + intro_height + gap
                usable_bottom = slide_height - int(slide_height * MARGIN_FRACTION)
                remaining = usable_bottom - new_top
                min_chart_height = int(slide_height * 0.35)
                if remaining < min_chart_height:
                    raise ValueError(
                        f"Slide {slide}'s existing body text leaves too little room "
                        f"for a chart below it -- shorten the body text, or add the "
                        f"chart to a slide whose body placeholder is empty (a "
                        f"title-only chunk)."
                    )
                top = new_top
                height = remaining

        with edit.related_parts(target_slide.part):
            graphic_frame = target_slide.shapes.add_chart(
                chart_xl_type, left, top, width, height, chart_data
            )
            chart = graphic_frame.chart
            _complete_chart(chart, chart_type == "pie" or len(series) > 1)
            if title:
                chart.has_title = True
                chart.chart_title.text_frame.text = title
            # Use the theme's text color so labels remain legible on dark slides.
            from lxml import etree
            from pptx.oxml.ns import qn

            theme_part = target_slide.slide_layout.slide_master.part.part_related_by(RT.THEME)
            theme_root = etree.fromstring(theme_part.blob)
            clr_scheme = theme_root.find(f".//{qn('a:clrScheme')}")
            text_color = read_scheme_color(clr_scheme, "dk1") if clr_scheme is not None else None
            if text_color:
                from pptx.dml.color import RGBColor

                chart.font.color.rgb = RGBColor.from_string(text_color)  # type: ignore[no-untyped-call]
        edit.scope.request(slide, graphic_frame.shape_id, "shape")
        result = edit.commit(edit.files)

        state_dir = Path(self._state_dir) if self._state_dir is not None else None
        preview_path, preview_skipped_reason = render_thumbnail(file_path, state_dir)
        return {
            **result,
            "path": self._scope.relative(file_path),
            "slide": slide,
            "chart_type": chart_type,
            "preview_path": preview_path,
            "preview_skipped_reason": preview_skipped_reason,
        }

    @locked_by_path
    def add_pptx_hyperlink(
        self,
        path: str,
        slide: int,
        shape_index: int | str,
        url: str,
        text: Optional[str] = None,  # noqa: UP045
    ) -> dict[str, object]:
        th.validate_hyperlink_url(url)
        edit, file_path, target_slide = self._edit_slide(path, slide)
        shape = th.get_shape_at_index(target_slide, slide, shape_index)
        edit.scope.link(slide, shape.shape_id, str(target_slide.part.partname.rels_uri).lstrip("/"))
        jump_target = th.resolve_slide_jump_target(edit.prs, slide, url)
        destination = url if jump_target is None else jump_target.part

        if text is None:
            set_link(_link_holder(shape), target_slide.part, destination)
            edit.relationships(target_slide.part)
            return {
                **edit.commit(edit.files),
                "path": self._scope.relative(file_path),
                "slide": slide,
                "shape_index": shape_index,
                "url": url,
                "text": None,
            }

        if not shape.has_text_frame:
            raise ValueError(
                f"AddLink: shape {shape_index} on slide {slide} has no text "
                "frame -- omit `text` to hyperlink the whole shape instead."
            )
        matching_run = None
        available_texts: list[str] = []
        for paragraph in shape.text_frame.paragraphs:
            for run in paragraph.runs:
                available_texts.append(run.text)
                if run.text == text:
                    matching_run = run
                    break
            if matching_run is not None:
                break
        if matching_run is None:
            raise ValueError(
                f"AddLink: no run with exact text {text!r} found in shape "
                f"{shape_index} on slide {slide} -- that shape's runs are: "
                f"{available_texts!r}. The text must match one whole run exactly; "
                "hyperlinking part of a run isn't supported."
            )
        set_link(matching_run._r.get_or_add_rPr(), target_slide.part, destination)  # noqa: SLF001
        edit.relationships(target_slide.part)
        result = edit.commit(edit.files)
        return {
            **result,
            "path": self._scope.relative(file_path),
            "slide": slide,
            "shape_index": shape_index,
            "url": url,
            "text": text,
        }
