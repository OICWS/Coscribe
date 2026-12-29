"""The Excel edits of the schema check, and the clean workbook they run on."""

from __future__ import annotations

from collections.abc import Iterator
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter, quote_sheetname

from coscribe.tools.office.xlsx.blocks import CHART_KINDS

from . import Call, Edit
from .stdio import local_session

NAME = "input.xlsx"

STYLES = {
    "head": {
        "bold": True,
        "fill": "1F3864",
        "color": "FFFFFF",
        "align": "center",
        "border": "thin",
    },
    "money": {"num": "#,##0.00", "italic": True, "size": 12, "font": "Arial", "indent": 1},
}
ROWS = [
    ["Field", "Tons", "Price"],
    ["North", 12, {"v": 3.5, "note": "Per ton"}],
    ["South", 9, "=B2*2"],
    ["2026-01-05", None, {"v": "=x", "text": True, "s": {"wrap": True, "underline": True}}],
]


def clean(folder: Path) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "Yields"
    for row in (["Field", "Tons", "Price"], ["North", 12, 3.5], ["South", 9, 4], ["East", 7, 5]):
        sheet.append(row)
    sheet["D2"] = "=B2*C2"
    book.create_sheet("Second")["A1"] = "=SUM(Yields!B2:B4)"
    made = folder / "made.xlsx"
    book.save(made)
    # openpyxl writes a font's settings in an order the schema doesn't allow; sort them.
    order = ("sz", "color", "name", "family", "scheme")
    with ZipFile(made) as source, ZipFile(folder / NAME, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "xl/styles.xml":
                data = _with_sorted_fonts(data, order)
            target.writestr(name, data)
    made.unlink()


def _with_sorted_fonts(styles: bytes, order: tuple[str, ...]) -> bytes:
    from lxml import etree

    root = etree.fromstring(styles)
    for font in root.iterfind("{*}fonts/{*}font"):
        font[:] = sorted(font, key=lambda item: order.index(etree.QName(item).localname))
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _place(path: Path) -> tuple[str, int, int]:
    """The first sheet, and the first free row and column after its cells."""
    book = load_workbook(path)
    sheet = book.worksheets[0]
    return sheet.title, sheet.max_row + 2, sheet.max_column + 2


def _write(name: str, **block: object) -> Edit:
    def calls(path: Path) -> Iterator[Call]:
        sheet, row, column = _place(path)
        at = f"{get_column_letter(column)}{row}"
        whole = {"sheet": sheet, "at": at, "rows": ROWS, **block}
        yield "WriteCells", {"path": NAME, "blocks": [whole], "styles": STYLES}

    return Edit(name, calls)


def _operate(name: str, *ops: dict[str, object]) -> Edit:
    """The operations on a small table (T1:V4) written beside the sheet's own cells."""

    def calls(path: Path) -> Iterator[Call]:
        sheet, _, column = _place(path)
        first, last = get_column_letter(column), get_column_letter(column + 2)
        second = get_column_letter(column + 1)
        rows = [["Field", "Tons", "Price"], ["North", 12, 3.5], ["South", 9, 4], ["East", 7, 5]]
        yield (
            "WriteCells",
            {"path": NAME, "blocks": [{"sheet": sheet, "at": f"{first}1", "rows": rows}]},
        )
        words = {
            "SHEET": sheet,
            "ALL": f"{first}1:{last}4",
            "PAIR": f"{first}1:{second}4",
            "HEAD": f"{first}1:{last}1",
            "NAMES": f"{first}2:{first}4",
            "NUMBERS": f"{second}2:{second}4",
            "XY": f"{second}1:{last}4",
            "FREE": f"{first}8",
            "COLUMNS": f"{first}:{last}",
            "SOURCE": f"={quote_sheetname(sheet)}!${first}$2:${first}$4",
            "REFERENCE": f"{quote_sheetname(sheet)}!${second}$2:${second}$4",
        }
        done = [
            {key: words.get(v, v) if isinstance(v, str) else v for key, v in op.items()}
            for op in ops
        ]
        yield "EditSpreadsheet", {"path": NAME, "ops": done}

    return Edit(name, calls)


def _sheet(op: str, **args: object) -> dict[str, object]:
    return {"op": op, "sheet": "SHEET", **args}


def _chart(kind: str, **args: object) -> dict[str, object]:
    source = {"scatter": "XY"}.get(kind, "PAIR" if "pie" in kind else "ALL")
    return _sheet("chart", kind=kind, source=source, at="FREE", title="Crops", **args)


def _rule(rule: str, **args: object) -> dict[str, object]:
    return _sheet("conditional", range="NUMBERS", rule=rule, **args)


NEW = {"path": "new.xlsx", "styles": STYLES}
EDITS = [
    Edit(
        "a new workbook",
        lambda _: iter(
            [
                (
                    "WriteCells",
                    {
                        **NEW,
                        "blocks": [
                            {"sheet": "One", "rows": ROWS, "row_styles": {"0": "head"}},
                            {
                                "sheet": "Two",
                                "from_csv": "data.csv",
                                "col_styles": ["head", "money"],
                            },
                        ],
                    },
                )
            ]
        ),
    ),
    _write("cells"),
    _write("styled cells", row_styles=["head"], col_styles=[None, "money"]),
    _write("filled down", rows=[["A", 1, "=2*3"]], fill_down_to=60, style="money"),
    _write("cells on a new sheet", sheet="Added", at="A1", style={"border": {"bottom": "medium"}}),
    Edit("recalculated", lambda _: iter([("RecalculateSpreadsheet", {"path": NAME})])),
    _operate(
        "add a sheet", {"op": "add_sheet", "name": "Extra", "index": 0, "tab_color": "FF0000"}
    ),
    _operate("rename a sheet", _sheet("rename_sheet", name="Renamed")),
    _operate(
        "delete a sheet",
        {"op": "add_sheet", "name": "Gone"},
        {"op": "delete_sheet", "sheet": "Gone"},
    ),
    _operate("colour a tab", _sheet("tab_color", color="00FF00")),
    _operate("set columns", _sheet("cols", cols="COLUMNS", width=20)),
    _operate("hide columns", _sheet("cols", cols="COLUMNS", hidden=True)),
    _operate("set rows", _sheet("rows", rows="1:2", height=30)),
    _operate("hide rows", _sheet("rows", rows="2:2", hidden=True)),
    _operate("freeze", _sheet("freeze", at="B2")),
    _operate("unfreeze", _sheet("freeze", at="B2"), _sheet("freeze")),
    _operate("merge", _sheet("merge", range="HEAD")),
    _operate(
        "undo a merge", _sheet("merge", range="HEAD"), _sheet("merge", range="HEAD", undo=True)
    ),
    *(_operate(f"{kind} chart", _chart(kind)) for kind in sorted(CHART_KINDS)),
    _operate(
        "chart with every setting",
        _chart(
            "column",
            x_title="Field",
            y_title="Tons",
            colors=["1F3864", "C00000"],
            stacked=True,
            labels=True,
            size=[12, 8],
            legend=False,
            gridlines=False,
            font={"size": 10, "latin": "Arial", "east_asian": "SimSun"},
            y_min=0,
            y_max=40,
            y_step=10,
        ),
    ),
    _operate(
        "scatter with names",
        _chart(
            "scatter",
            point_labels="NAMES",
            x_min=0,
            x_max=20,
            x_step=5,
            x_cross=0,
            y_cross=0,
        ),
    ),
    _operate("pie of pie", _chart("pie_of_pie", split=2, combined_label="Rest", labels=True)),
    _operate("delete a chart", _chart("line"), _sheet("delete_chart", at="FREE")),
    _operate("colour scale", _rule("color_scale", colors=["FFFFFF", "FF0000"])),
    _operate("data bar", _rule("data_bar", colors=["638EC6"])),
    _operate("cell rule", _rule("cell", operator="between", values=[1, 10], fill="FFC7CE")),
    _operate("formula rule", _rule("formula", formula="1=1", color="9C0006", fill="FFC7CE")),
    _operate("top rule", _rule("top", rank=2, fill="C6EFCE")),
    _operate("list", _sheet("validation", range="NAMES", list=["North", "South"], message="Pick")),
    _operate("list from cells", _sheet("validation", range="NAMES", source="SOURCE")),
    _operate(
        "print setup",
        _sheet("print", landscape=True, fit_width=1, repeat_rows="1:1", area="ALL"),
    ),
    _operate("name", {"op": "name", "name": "Tons_here", "ref": "REFERENCE"}),
    _operate("check boxes", _sheet("checkboxes", range="NAMES", link="FREE", checked=True)),
]


def sales_book(path: Path) -> None:
    """Native saved values and chart points, including a shared string used twice."""
    from xlsxwriter import Workbook as ExcelFile

    with ExcelFile(str(path)) as book:
        sheet = book.add_worksheet("Q1 Sales")
        board = book.add_worksheet("Board")
        amount = book.add_format({"num_format": "#,##0.00", "bold": True})
        sheet.freeze_panes(1, 1)
        sheet.set_column("A:E", 16)
        sheet.write_row("A1", ["Region", "Units", "Price", "Revenue", "Memo"])
        for idx, (label, units, price) in enumerate((("East", 10, 12), ("西区", 20, 25)), 2):
            sheet.write_row(f"A{idx}", [label, units, price])
            sheet.write_formula(f"D{idx}", f"=B{idx}*C{idx}", amount, units * price)
            sheet.write_string(f"E{idx}", "same")
        sheet.write_formula("D4", "=SUM(D2:D3)", amount, 620)
        sheet.write_blank("B4", None, amount)
        sheet.write_comment("B2", "Orders only")
        sheet.set_footer("&RConfidential")
        sheet.merge_range("A6:C6", "Keep together")
        book.define_name("RevenueTotal", "='Q1 Sales'!$D$4")
        board.write_formula("B1", "='Q1 Sales'!D4+2", amount, 622)
        chart = book.add_chart({"type": "column"})
        chart.add_series(
            {
                "name": "='Q1 Sales'!$D$1",
                "categories": "='Q1 Sales'!$A$2:$A$3",
                "values": "='Q1 Sales'!$D$2:$D$3",
            }
        )
        board.insert_chart("C2", chart)


def input_copy(source: Path) -> Path:
    from coscribe_xlsx import CellReplacement

    from coscribe.tools.office.xlsx import SpreadsheetToolkit, edit_xlsx_copy, inspect_xlsx

    toolkit = SpreadsheetToolkit(source.parent)
    page = inspect_xlsx(toolkit, source.name, "Q1 Sales", "A2:E2")
    assert [cell.value for cell in page.cells] == ["East", 10, 12, None, "same"]
    changes = [
        CellReplacement("Q1 Sales", "A2", "East", "港口"),
        CellReplacement("Q1 Sales", "B2", 10, 11),
        CellReplacement("Q1 Sales", "E2", "same", "=literal"),
    ]
    target = source.with_name("checked.xlsx")
    result = edit_xlsx_copy(toolkit, source.name, target.name, page.revision, changes)
    assert result.receipt["collateral"] == []
    assert target.read_bytes() == result.data
    return target


async def local_input_copy(source: Path) -> Path:
    """Drive the same edit through the local server from a client's inspection."""
    digest = sha256(source.read_bytes()).hexdigest()
    output = source.with_name("local checked.xlsx")
    area = {"path": source.name, "sheet": "Q1 Sales", "range": "A2:E2"}
    requested = {"A2": "港口", "B2": 11, "E2": "=literal"}
    async with local_session(source.parent) as client:
        inspected = await client.call_tool("inspect_xlsx", area)
        assert not inspected.isError and inspected.structuredContent, inspected
        page = inspected.structuredContent
        assert page["revision"] == digest
        operations = [
            {
                "sheet": page["sheet"],
                "cell": c["address"],
                "old_value": c["value"],
                "new_value": requested[c["address"]],
            }
            for c in page["cells"]
            if c["address"] in requested and not c["reason"]
        ]
        assert len(operations) == len(requested)
        result = await client.call_tool(
            "edit_xlsx",
            {
                "path": source.name,
                "output": output.name,
                "revision": page["revision"],
                "operations": operations,
            },
        )
        assert not result.isError and result.structuredContent, result
        saved = result.structuredContent
        assert saved["source_revision"] == digest
        assert saved["revision"] == sha256(output.read_bytes()).hexdigest()
        assert saved["receipt"]["collateral"] == []
        read = await client.call_tool("inspect_xlsx", {**area, "path": saved["path"]})
        assert not read.isError and read.structuredContent, read
        assert read.structuredContent["revision"] == saved["revision"]
        assert [c["value"] for c in read.structuredContent["cells"]] == [
            "港口",
            11,
            12,
            None,
            "=literal",
        ]
        # A separate comparison where the scope omits one changed input must name it.
        partial = await client.call_tool(
            "check_edit",
            {
                "before": source.name,
                "after": saved["path"],
                "scope": [
                    {"sheet": page["sheet"], "cell": cell, "field": "value"}
                    for cell in ("A2", "B2")
                ],
            },
        )
        assert not partial.isError and partial.structuredContent, partial
        receipt = partial.structuredContent["receipt"]
        assert receipt["collateral"] == ["cell Q1 Sales!E2"]
        assert receipt["unverified"]
    return output
