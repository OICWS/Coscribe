from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from coscribe_xlsx import CellReplacement, EditResult, WorkbookSnapshot, edit_copy, inspect_file

from ..._document_commit import publish_copy, reserve_files
from ..._file_locks import locked_by_path
from ..._workspace import WorkspaceScope
from .build import modify_workbook, recalculate_workbook, write_cells
from .chat_chart import ChartKind, read_chat_chart
from .csv_blocks import expand_blocks
from .read_view import read_workbook

if TYPE_CHECKING:
    from .drafts import CellDrafts


@locked_by_path
def inspect_xlsx(
    toolkit: SpreadsheetToolkit, /, path: str, sheet: str | None = None, area: str | None = None
) -> WorkbookSnapshot:
    """Bounded copy-edit anchors with the same read grants as the spreadsheet view."""
    return inspect_file(toolkit._check_readable(path), sheet, area)


def edit_xlsx_copy(
    toolkit: SpreadsheetToolkit,
    /,
    path: str,
    output_path: str,
    revision: str,
    operations: Sequence[CellReplacement],
) -> EditResult:
    """Publish only a verified new workbook under the App's existing grants."""
    source = toolkit._check_readable(path)
    target = toolkit._scope.resolve(output_path, write=True)
    with reserve_files(source, target):
        return edit_copy(source, target, revision, operations, publish=publish_copy)


class SpreadsheetToolkit:
    def __init__(
        self,
        root: str | Path,
        *,
        state_dir: str | Path | None = None,
        extra_readable: Sequence[str | Path] = (),
        extra_writable: Sequence[str | Path] = (),
    ) -> None:
        # `state_dir` keeps the constructor every office toolkit shares, which the approval
        # preview builds each of the same way (conversation/edit_preview.py).
        del state_dir
        self._scope = WorkspaceScope(
            root, extra_readable=extra_readable, extra_writable=extra_writable
        )

    @staticmethod
    def drafts(state_dir: Path, thread_id: str) -> CellDrafts:
        from .drafts import CellDrafts

        return CellDrafts(state_dir, thread_id)

    def _check_readable(self, path: str) -> Path:
        file_path = self._scope.resolve(path)
        if not file_path.exists():
            raise ValueError(f"File does not exist: {path}")
        if not file_path.is_file():
            raise ValueError(f"Path is not a file: {path}")
        return file_path

    @locked_by_path
    def read_xlsx(self, path: str, sheet: str | None = None, cell_range: str | None = None) -> str:
        file_path = self._check_readable(path)
        return read_workbook(file_path, sheet, cell_range)

    @locked_by_path
    def chart_xlsx(
        self,
        path: str,
        sheet: str,
        kind: ChartKind,
        title: str,
        label_range: str,
        series_ranges: list[str],
        unit: str = "",
        top: int = 0,
        rest_label: str = "Other",
    ) -> dict[str, object]:
        file_path = self._check_readable(path)
        chart = read_chat_chart(
            file_path, sheet, kind, title, label_range, series_ranges, unit, top, rest_label
        )
        # The chat opens a relative path against the workspace root, so a workbook in another
        # allowed folder keeps its absolute path.
        inside = file_path.is_relative_to(self._scope.root)
        return {**chart, "path": self._scope.relative(file_path) if inside else str(file_path)}

    @locked_by_path
    def recalc_xlsx(self, path: str) -> dict[str, object]:
        file_path = self._check_readable(path)
        result = recalculate_workbook(self._scope.resolve(path, write=True))
        return {
            "path": self._scope.relative(file_path),
            **({"receipt": result["receipt"]} if "receipt" in result else {}),
            "status": result["status"],
            "skipped_reason": result.get("skipped_reason"),
            "total_formulas": result.get("total_formulas"),
            "total_errors": result.get("total_errors"),
            "error_locations": result.get("error_locations"),
            "unchecked": result.get("unchecked"),
        }

    @locked_by_path
    def write_xlsx_cells(
        self,
        path: str,
        blocks: list[dict[str, Any]],
        styles: dict[str, Any] | None = None,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        file_path = self._scope.resolve(path, write=True)
        report = write_cells(file_path, expand_blocks(self._scope, blocks), styles, overwrite)
        return {**report, "path": self._scope.relative(Path(report["path"]))}

    @locked_by_path
    def modify_xlsx(self, path: str, ops: list[dict[str, Any]]) -> dict[str, Any]:
        report = modify_workbook(self._scope.resolve(path, write=True), ops)
        return {**report, "path": self._scope.relative(Path(report["path"]))}
