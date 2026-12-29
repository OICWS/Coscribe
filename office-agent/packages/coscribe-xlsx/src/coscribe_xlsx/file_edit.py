"""Write a complete, verified copy next to an exclusive destination."""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory, mkstemp

from .editing import CellReplacement, EditResult, edit_workbook
from .inspection import WorkbookSnapshot, inspect_workbook
from .package import MAX_XLSX_BYTES, EditRefused, StaleRevision

Publisher = Callable[[Path, Path, Path, str, str], None]


def _read(path: Path) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(MAX_XLSX_BYTES + 1)
    if len(data) > MAX_XLSX_BYTES:
        raise EditRefused("The Excel file exceeds 64 MiB.")
    return data


def inspect_file(
    source: Path, sheet: str | None = None, area: str | None = None
) -> WorkbookSnapshot:
    """Inspect only the bounded bytes that a copy operation could consume."""
    if source.suffix.lower() != ".xlsx":
        raise EditRefused("Choose a .xlsx workbook.")
    return inspect_workbook(_read(source), sheet, area)


def _check_source(source: Path, revision: str) -> None:
    try:
        if sha256(_read(source)).hexdigest() == revision:
            return
    except OSError as error:
        raise StaleRevision("Cannot recheck the source Excel file.") from error
    raise StaleRevision("The Excel file changed during editing. Inspect it again.")


def _withdraw(stage: Path, output: Path, revision: str) -> None:
    # Only discard our own link. If someone else replaced the output between
    # the check and the rename, put their file back without overwriting a third one.
    def ours(path: Path) -> bool:
        return (
            os.path.samestat(stage.lstat(), path.lstat())
            and sha256(_read(path)).hexdigest() == revision
        )

    try:
        if not ours(output):
            return
    except FileNotFoundError:
        return
    fd, name = mkstemp(dir=output.parent, prefix=".coscribe-recovery-")
    os.close(fd)
    held = Path(name)
    try:
        os.replace(output, held)
    except OSError:
        held.unlink(missing_ok=True)
        raise
    if not ours(held):
        try:
            os.link(held, output, follow_symlinks=False)
        except OSError as error:
            raise StaleRevision(f"Source changed. Keep the recovered file {held.name}.") from error
    held.unlink()


def _publish(source: Path, output: Path, stage: Path, revision: str, result: str) -> None:
    _check_source(source, revision)
    os.link(stage, output)
    try:
        _check_source(source, revision)
    except ValueError:
        _withdraw(stage, output, result)
        raise


def edit_copy(
    source: Path,
    output: Path,
    revision: str,
    operations: Sequence[CellReplacement],
    *,
    publish: Publisher = _publish,
) -> EditResult:
    """Edit an existing .xlsx. The app supplies its own reserved-path publication."""
    if source.suffix.lower() != ".xlsx" or output.suffix.lower() != ".xlsx":
        raise EditRefused("Choose a .xlsx source and a new .xlsx output.")
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Choose a new file. {output.name} already exists.")
    if not output.parent.is_dir():
        raise EditRefused("The output directory does not exist.")
    result = edit_workbook(_read(source), revision, operations)
    with TemporaryDirectory(dir=output.parent) as folder:
        stage = Path(folder) / "copy.xlsx"
        stage.write_bytes(result.data)
        if sha256(_read(stage)).hexdigest() != result.revision:
            raise EditRefused("The staged Excel copy changed before publication.")
        publish(source, output, stage, revision, result.revision)
        if output.is_symlink() or sha256(_read(output)).hexdigest() != result.revision:
            raise EditRefused("The published Excel file no longer matches the checked copy.")
    return result
