from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Literal, Optional

from ....runtime import get_tool_metadata, tool_metadata
from ..._output_truncation import cap_read_output
from ..._revisions import mark_office_tools
from .toolkit import SpreadsheetToolkit

_LARGE = (
    "read one sheet with the sheet argument; to count, filter or total a large sheet, use a "
    "script with pandas instead of reading it"
)
# Asked to "draw" a chart of a workbook's data, the model reached for a plotting script and
# handed back a picture in a new document; at the moment it has the data in hand it hears that
# the chart belongs in this workbook, editable and tied to the cells. Asked for boxes to tick,
# it typed "□" or built a dropdown, not knowing a real check box was one op away.
_CHART_NOTE = (
    "\n\nUse ShowSpreadsheetChart for a chart in the chat. A chart placed in the workbook goes "
    "in as a native Excel chart "
    "(EditSpreadsheet's chart op: column, bar, line, pie, pie of pie, area, scatter, with axis "
    'ranges, reference lines, point labels and fonts; the "Excel Spreadsheets" skill shows how), '
    "not a picture drawn by a script or a copy in another file, unless the person asked for "
    "one. Boxes to tick go in as real check boxes linked to cells (EditSpreadsheet's checkboxes "
    'op), not a "□" typed into the text or a dropdown.'
)
# openpyxl's insert_rows moves cells but not the formulas that point at them, so a row a script
# inserts leaves every total below it reading the wrong rows; the model reaches for one unless told.
_ROWS_NOTE = (
    "\n\nNew figures for something this sheet already lists (a customer, an item, a date) go "
    "into that existing row and column, added to what is there, not into a new row. Inserting "
    "rows with a script (openpyxl's insert_rows) leaves every formula pointing at the old rows: "
    "keep the existing rows, formulas and totals where they are, and put a new summary on its "
    "own sheet or below the data."
)

_EDIT_NOTE = (
    "\n\nFor a small change to this workbook, use the table and Layout above. "
    "If the Excel Spreadsheets skill is available and not yet loaded, call it now "
    '(when deferred, UseTool(name="Skill", arguments={"name":"Excel Spreadsheets"})). '
    "The skill gives the call signatures. Use one WriteCells call for all blocks. "
    "It fits new columns, recalculates and checks the saved file. Use its saved layout "
    "and feature report instead of inspecting the XML or running scripts."
)

_NOTES = _CHART_NOTE + _ROWS_NOTE + _EDIT_NOTE


def _after_edit(
    report: dict[str, Any], final_check: Callable[[str], dict[str, Any]] | None
) -> dict[str, Any]:
    """Point to the final check while the agent has the actual output path and results."""
    note = ""
    if report.get("saved_as_copy"):
        note = "Deliver this copy. Never replace the original or delete the copy. "
        if report.get("retained_in_copy"):
            note += "Features in retained_in_copy are preserved and need no repair. "
    if final_check is not None:
        try:
            report["document_check"] = final_check(report["path"])
        except Exception as exc:
            # The edit was already saved. Do not report a failed write or invite a retry.
            report["document_check"] = {"not_checked": {"CheckDocument": str(exc)}}
        report["next_step"] = note + (
            "Review the edit and document_check. Fix errors and report missing checks. "
            "SendUserFile directly if clean. Any later edit requires a fresh check."
        )
        return report
    report["next_step"] = note + (
        "Review the saved results above. If complete with no errors, call CheckDocument "
        "directly on the returned path, then SendUserFile. Skip extra reads, scripts "
        "and cosmetic rewrites."
    )
    return report


def _excel(
    func: Callable[..., Any], name: str, risk: Literal["READ", "WRITE_LOCAL"]
) -> Callable[..., Any]:
    return tool_metadata(func, name=name, risk_category=risk, category="documents")


def _spreadsheet_read_tools(toolkit: SpreadsheetToolkit) -> list[Callable[..., Any]]:
    # `Optional[str]`, not `str | None`: aisuite unwraps only typing.Optional and writes a PEP 604
    # union as the type "str | None", which Gemini's strict OpenAPI-subset schema rejects.
    def read_xlsx(path: str, sheet: Optional[str] = None) -> str:  # noqa: UP045
        """Read an Excel (.xlsx) file under the workspace as markdown tables.

        Without `sheet`, every sheet is rendered as a `## <sheet name>`
        heading followed by its table -- a full workbook overview in one
        call. With `sheet`, only that sheet's table is rendered (no
        heading) -- use this to avoid spending context on sheets you don't
        need in a workbook with many/large sheets.

        Args:
            path: file to read, relative to the workspace root
            sheet: sheet name to read; omit to read every sheet
        """
        return cap_read_output(toolkit.read_xlsx(path=path, sheet=sheet), _LARGE) + _NOTES

    def show_chart(
        path: str,
        sheet: str,
        kind: Literal["bar", "line", "stacked", "pie"],
        title: str,
        label_range: str,
        series_ranges: list[str],
        unit: str = "",
        top: int = 0,
        rest_label: str = "Other",
    ) -> dict[str, object]:
        """Show a read-only chart of workbook data directly in the chat.

        Line for a trend, bar for a comparison, stacked for parts of each total, pie for the
        shares of one total. Use this when asked to show a chart in the chat, or when a chart
        makes an analysis easier to read. Continue with a plain-text takeaway, or explain what
        data is missing if the chart cannot be drawn. The person can then add it to the
        workbook or a document from the card.

        A label range lists the categories without a header (A2:A7): up to 24, 8 for a pie
        and 120 for a line. Each of one to four series ranges (exactly one for pie) starts with its
        heading followed by the numbers (B1:B7). Horizontal ranges work too: label B1:E1 and
        series A2:E2. With more categories, set top to keep the largest ones by the first
        series and add up the rest as one category named rest_label (in the user's language).
        All series use the same unit. Provide a unit only when the workbook makes it clear
        (e.g. CAD). Percent-formatted Excel cells retain their percentages automatically.

        Args:
            path: workbook path relative to the workspace
            sheet: worksheet name
            kind: bar, line, stacked or pie
            title: short chart title in the user's language
            label_range: A1 range for the category labels, without the heading
            series_ranges: A1 ranges for numeric series, including a heading per series
            unit: shared unit such as CAD or orders, or empty if there is no explicit unit
            top: 0 to show every category, or how many of the largest to keep
            rest_label: the name of the category that adds up the rest when top is set
        """
        return toolkit.chart_xlsx(
            path, sheet, kind, title, label_range, series_ranges, unit, top, rest_label
        )

    return [
        _excel(read_xlsx, "ReadSpreadsheet", "READ"),
        tool_metadata(
            show_chart, name="ShowSpreadsheetChart", risk_category="READ", category="interaction"
        ),
    ]


def build_spreadsheet_tools(
    root: str | Path,
    *,
    state_dir: str | Path | None = None,
    thread_id: str | None = None,
    final_check: Callable[[str], dict[str, Any]] | None = None,
    extra_readable: Sequence[str | Path] = (),
    extra_writable: Sequence[str | Path] = (),
) -> list[Callable[..., Any]]:
    """Return the tool callables the Coordinator agent can call, bound to `root`
    (plus any user-configured extra_readable/extra_writable directories)."""
    toolkit = SpreadsheetToolkit(
        root, state_dir=state_dir, extra_readable=extra_readable, extra_writable=extra_writable
    )

    def recalc_xlsx(path: str) -> dict[str, object]:
        """Recalculate every formula in an existing Excel (.xlsx) file and
        write the computed values into it.

        WriteCells and EditSpreadsheet already do this after every
        write, so you don't need to call this after them. Use it for a
        file that already has formulas but wasn't written by them (e.g.
        one the user attached), or to re-verify a workbook you've since
        edited some other way.

        `status` in the response is `"success"`, `"errors_found"` (fix the
        cells `error_locations` names and recalc again), or `"skipped"`
        (the formula engine could not read the workbook -- see
        `skipped_reason`).

        Args:
            path: file to recalculate, relative to the workspace root
        """
        return toolkit.recalc_xlsx(path=path)

    def write_xlsx_cells(
        path: str,
        blocks: list[dict[str, Any]],
        styles: dict[str, Any] | None = None,
        overwrite: bool = False,
        final: bool = False,
    ) -> dict[str, Any]:
        """Write blocks of cells, with their styles, into an Excel spreadsheet (new if missing).

        Write a whole table, or a whole workbook, in one call: every block in `blocks` is written,
        then the workbook is recalculated and checked.

        A block: {"sheet": "Summary", "at": "A1", "rows": [[...], [...]], ...}
        - rows: a list of rows; a cell is a number, text, true/false, null (left empty), a
          formula "=SUM(B2:B9)", or {"v": value | "f": "=formula", "s": style, "note": "...",
          "text": true (the value as written, never a formula or a date)}.
          Text written as 2026-01-05 (or 2026-01-05 14:30) becomes a real date.
        - style / row_styles / col_styles: a style for the block, by row or by column position
          (a list, or {"0": style}); a cell's own "s" wins, then the row's, then the column's.
        - like: "C2" gives every cell the look of that cell; like_row: 7 gives each cell the look
          of its own column in row 7. Use one when adding to a table the user already has.
        - fill_down_to: 20 repeats the block's last row down to row 20, formulas moved with it.
        - from_csv: "data.csv" instead of rows copies a CSV file of the workspace, numbers as
          numbers: a large table is never retyped.
        A sheet that does not exist is created.

        A style is a name defined in `styles` ({"head": {...}}) or inline: bold, italic,
        underline, wrap (true/false), color and fill ("1F3864"), font, size, num (a number
        format: "#,##0", "0.0%", "yyyy-mm-dd", '#,##0"元"'), align (left/center/right),
        valign (top/center/bottom), indent, border ("thin", or {"bottom": "medium"}).

        Results are formulas over the inputs, never numbers you computed. Cells that already hold
        something else are not written over unless overwrite is true; the refusal names them.

        Returns `formula_results` (each formula written and the value it computed: check them),
        `recalc` (formula errors), and `findings` by cell: fix them with another call. A user's
        workbook that would lose something openpyxl cannot keep is saved as "<name>
        (coscribe).xlsx" instead (`saved_as_copy`, `lost_if_saved_over_original`): tell the user.

        Args:
            path: the .xlsx file, relative to the workspace root
            blocks: the blocks to write, as described above
            styles: named styles the blocks refer to
            overwrite: write over cells that hold something else
            final: include CheckDocument for this revision on the last edit
        """
        return _after_edit(
            toolkit.write_xlsx_cells(path=path, blocks=blocks, styles=styles, overwrite=overwrite),
            final_check if final else None,
        )

    def modify_xlsx(path: str, ops: list[dict[str, Any]], final: bool = False) -> dict[str, Any]:
        """Change a workbook's sheets, layout and objects: charts, rules, lists, print setup.

        `ops` is a list, applied in order, of:
        - {"op": "add_sheet", "name", "index"?, "tab_color"?}, {"op": "rename_sheet", "sheet",
          "name"}, {"op": "delete_sheet", "sheet"}, {"op": "tab_color", "sheet", "color"}
        - {"op": "cols", "sheet", "cols": "B:D", "width"?, "hidden"?}, {"op": "rows", "sheet",
          "rows": "1:2", "height"?, "hidden"?}
        - {"op": "freeze", "sheet", "at": "A2"} (no "at" unfreezes), {"op": "merge", "sheet",
          "range": "A1:D1", "undo"?}
        - {"op": "chart", "sheet", "kind": column|bar|line|pie|pie_of_pie|bar_of_pie|area|scatter,
          "source": "A1:C13" or "Data!A1:C13", "at": "E2", "title"?, "x_title"?, "y_title"?,
          "colors"?: [hex per series], "stacked"?, "labels"?, "size"?: [width_cm, height_cm],
          "legend"?: false, "gridlines"?: false, "font"?: {"size", "latin", "east_asian"}, "x_min"?,
          "x_max"?, "y_min"?, "y_max"?, "x_cross"?/"y_cross"? (where the axes cross), "x"?: a
          scatter's x column (each source column a y series), "point_labels"?: names per point,
          "columns"?: ["D"] (only these source columns, e.g. "A3:L12" with ["B", "C"]: no copy is
          needed), "by_rows"?: true (a table laid across: row 1 the categories, each row under it a
          series), "x_step"?/"y_step"? (gridline gap), "split"? (an of-pie chart: how many last rows
          form the second pie, default 3)}. Row 1 names the series, column 1 the categories. Empty
          source cells are gaps, so chart the input cells. Place it beside its table.
        - {"op": "conditional", "sheet", "range", "rule": color_scale|data_bar|cell|formula|top,
          "colors"?, "operator"? (greaterThan, lessThan, between, equal...), "values"?,
          "formula"?, "fill"?, "color"?, "rank"?}
        - {"op": "validation", "sheet", "range", "list": ["Open", "Done"] or
          "source": "=Lists!A1:A5", "message"?}
        - {"op": "print", "sheet", "landscape"?, "fit_width"?: 1, "repeat_rows"?: "1:1", "area"?}
        - {"op": "name", "name", "ref": "Sheet1!$B$2:$B$9"}, {"op": "delete_chart", "sheet", "at"?}
        - {"op": "checkboxes", "sheet", "range": "B5:C68", "link": "H5", "checked"?, "empty_cells"?,
          "list"?: "I5", "list_with"?: "A"}: a check box in each cell with text, by rows, linked to
          cells down from `link` (TRUE/FALSE); `list`: the ticked items listed there, closing up.

        Returns `recalc` and `findings`, and keeps a user's workbook as WriteCells does.

        Args:
            path: the .xlsx file, relative to the workspace root
            ops: the operations, as described above
            final: include CheckDocument for this revision on the last edit
        """
        return _after_edit(toolkit.modify_xlsx(path=path, ops=ops), final_check if final else None)

    registered = _spreadsheet_read_tools(toolkit) + [
        _excel(recalc_xlsx, "RecalculateSpreadsheet", "WRITE_LOCAL"),
        _excel(write_xlsx_cells, "WriteCells", "WRITE_LOCAL"),
        _excel(modify_xlsx, "EditSpreadsheet", "WRITE_LOCAL"),
    ]
    if state_dir is not None and thread_id is not None:
        get_tool_metadata(write_xlsx_cells).keep_conflict = toolkit.drafts(
            Path(state_dir), thread_id
        ).keep
    return mark_office_tools(registered, toolkit._scope)
