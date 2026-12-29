"""Write a complete, verified copy next to an exclusive destination."""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory, mkstemp

from .editing import EditResult, ParagraphReplacement, StaleRevision, edit_document
from .form_edit import FormAnswer, fill_form
from .form_inspection import MAX_FIELDS, FormSnapshot, inspect_form
from .inspection import MAX_DOCX_BYTES, MAX_PARAGRAPHS, DocumentSnapshot, inspect_document

Publisher = Callable[[Path, Path, Path, str, str], None]


def _read(path: Path) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(MAX_DOCX_BYTES + 1)
    if len(data) > MAX_DOCX_BYTES:
        raise ValueError("The Word file exceeds 64 MiB.")
    return data


def inspect_file(source: Path, *, offset: int = 0, limit: int = MAX_PARAGRAPHS) -> DocumentSnapshot:
    """Inspect only the bounded bytes that a copy operation could consume."""
    if source.suffix.lower() != ".docx":
        raise ValueError("Choose a .docx document.")
    return inspect_document(_read(source), offset=offset, limit=limit)


def inspect_form_file(source: Path, *, offset: int = 0, limit: int = MAX_FIELDS) -> FormSnapshot:
    """Inspect body controls and legacy fields in a bounded Word package."""
    if source.suffix.lower() != ".docx":
        raise ValueError("Choose a .docx document.")
    return inspect_form(_read(source), offset=offset, limit=limit)


def _check_source(source: Path, revision: str) -> None:
    try:
        if sha256(_read(source)).hexdigest() == revision:
            return
    except OSError as error:
        raise StaleRevision("Cannot recheck the source Word file.") from error
    raise StaleRevision("The Word file changed during editing. Inspect it again.")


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
    operations: Sequence[ParagraphReplacement],
    *,
    publish: Publisher = _publish,
) -> EditResult:
    """Edit an existing .docx. The app supplies its own reserved-path publication."""
    return _copy(
        source, output, revision, lambda data: edit_document(data, revision, operations), publish
    )


def fill_copy(
    source: Path,
    output: Path,
    revision: str,
    operations: Sequence[FormAnswer],
    *,
    publish: Publisher = _publish,
) -> EditResult:
    """Publish a checked Word form under the same rules as a paragraph copy."""
    return _copy(
        source, output, revision, lambda data: fill_form(data, revision, operations), publish
    )


def _copy(
    source: Path,
    output: Path,
    revision: str,
    edit: Callable[[bytes], EditResult],
    publish: Publisher,
) -> EditResult:
    if source.suffix.lower() != ".docx" or output.suffix.lower() != ".docx":
        raise ValueError("Choose a .docx source and a new .docx output.")
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Choose a new file. {output.name} already exists.")
    if not output.parent.is_dir():
        raise ValueError("The output directory does not exist.")
    result = edit(_read(source))
    with TemporaryDirectory(dir=output.parent) as folder:
        stage = Path(folder) / "copy.docx"
        stage.write_bytes(result.data)
        if sha256(_read(stage)).hexdigest() != result.revision:
            raise ValueError("The staged Word copy changed before publication.")
        publish(source, output, stage, revision, result.revision)
        if output.is_symlink() or sha256(_read(output)).hexdigest() != result.revision:
            raise ValueError("The published Word file no longer matches the checked copy.")
    return result
