"""Read a bounded workbook range through the standalone spreadsheet engine."""

from pathlib import Path

import anyio.to_thread
import coscribe_xlsx
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from .office_inputs import read_package
from .workspace import scoped_file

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
