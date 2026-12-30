"""Read workbook ranges and edit new copies through the spreadsheet engine."""

from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

import anyio.to_thread
import coscribe_xlsx
from coscribe_xlsx import MAX_REPLACEMENTS
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from .office_inputs import read_package
from .workspace import scoped_file, scoped_output

EXTENSIONS = frozenset({".xlsx"})


def _read(root: Path, path: str, sheet: str | None, area: str | None) -> coscribe_xlsx.SheetReading:
    file = scoped_file(root, path, EXTENSIONS)
    try:
        return coscribe_xlsx.read_sheet(read_package(file), sheet, area)
    except ToolError:
        raise
    except coscribe_xlsx.SheetReadError as exc:
        raise ToolError(str(exc)) from None
    except Exception:
        # Parsing errors can include private cell contents.
        raise ToolError("Could not read this workbook. Check the XLSX file.") from None


def register(server: FastMCP, root: Path) -> None:
    @server.tool(
        title="Read Sheet",
        annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False),
    )
    async def read_sheet(
        path: str, sheet: str | None = None, range: str | None = None
    ) -> coscribe_xlsx.SheetReading:
        """List worksheets or read values, formulas and stored results from an XLSX range.

        Use a path relative to the shared folder. Omit sheet and range to list worksheets,
        or give a worksheet name and an A1 range such as B2:C5 (up to 1,000 cells).
        Formulas have a separate cached_value. It is unverified when present and missing
        otherwise. No formulas are recalculated.
        """
        return await anyio.to_thread.run_sync(_read, root, path, sheet, range)


class Replacement(BaseModel, extra="forbid", strict=True):
    sheet: str
    cell: str
    old_value: str | int | float | bool | None
    new_value: str | int | float | bool | None


def _inspect(root: Path, path: str, sheet: str | None, area: str | None) -> dict[str, Any]:
    source = scoped_file(root, path, EXTENSIONS)
    try:
        page = coscribe_xlsx.inspect_file(source, sheet, area)
    except coscribe_xlsx.EditRefused as exc:
        raise ToolError(str(exc)) from None
    except Exception:
        raise ToolError("Cannot inspect this Excel file. Check the workbook and range.") from None
    return {"ok": True, **asdict(page)}


def _edit(
    root: Path, path: str, output: str, revision: str, operations: list[Replacement]
) -> dict[str, Any]:
    source = scoped_file(root, path, EXTENSIONS)
    target = scoped_output(root, output, ".xlsx")
    batch = [coscribe_xlsx.CellReplacement(**op.model_dump()) for op in operations]
    try:
        result = coscribe_xlsx.edit_copy(source, target, revision, batch)
    except FileExistsError:
        raise ToolError("Choose a new Excel output file. The destination already exists.") from None
    except coscribe_xlsx.EditRefused as exc:
        raise ToolError(str(exc)) from None
    except Exception:
        raise ToolError(
            "Could not verify or save the Excel copy. Check the workbook and output folder."
        ) from None
    return {
        "ok": True,
        "path": target.relative_to(root).as_posix(),
        "source_revision": revision,
        "revision": result.revision,
        "changed_members": result.changed_members,
        "receipt": result.receipt,
    }


def register_local(server: FastMCP, root: Path) -> None:
    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def inspect_xlsx(
        path: str, sheet: str | None = None, range: str | None = None
    ) -> dict[str, Any]:
        """Read a .xlsx revision and locate typed input values and formats.

        Use a relative path. Omit sheet and range to list sheets, or supply the exact
        sheet name and an A1 range of up to 1,000 cells and 160,000 characters.
        A reason rules out editing that cell. Only use the same revision across ranges.
        """
        return await anyio.to_thread.run_sync(_inspect, root, path, sheet, range)

    @server.tool(
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
    )
    async def edit_xlsx(
        path: str,
        output: str,
        revision: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")],
        operations: Annotated[list[Replacement], Field(min_length=1, max_length=MAX_REPLACEMENTS)],
    ) -> dict[str, Any]:
        """Replace existing input values in a new .xlsx copy and verify dependent caches.

        Use relative paths and a fresh output. From inspect_xlsx take one revision,
        exact sheet names, A1 addresses and typed old_value entries. Supply each
        new_value as a number, boolean, literal text (even with a leading =) or null
        to clear. Limit the batch to 100 distinct cells and 160,000 characters.
        No formula or structure edits. A refusal stops the batch. Inspect the copy
        and match the saved revision and values to the request.
        """
        return await anyio.to_thread.run_sync(_edit, root, path, output, revision, operations)
