"""Path-based operations shared by the standalone command and local hosts."""

from collections.abc import Sequence
from pathlib import Path

from ._output import publish_copy
from .editing import EditOperation, EditResult, StaleRevision, edit_deck
from .inspection import MAX_DECK_BYTES, DeckSnapshot, inspect_deck
from .pictures import MAX_ASSET_BYTES


def _read(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"{path.name} exceeds {limit} bytes")
    return data


def read_picture(path: Path) -> bytes:
    return _read(path, MAX_ASSET_BYTES)


def inspect_file(path: Path) -> DeckSnapshot:
    return inspect_deck(
        _read(path, MAX_DECK_BYTES),
        include_cells=True,
        include_bounds=True,
        include_replacements=True,
    )


def edit_copy(
    source: Path, output: Path, revision: str, operations: Sequence[EditOperation]
) -> EditResult:
    """Publish a complete new copy only while the inspected source still matches."""
    if output.suffix.lower() != ".pptx":
        raise ValueError("Choose a new .pptx file")
    data = _read(source, MAX_DECK_BYTES)
    result = edit_deck(data, revision, operations)
    if _read(source, MAX_DECK_BYTES) != data:
        raise StaleRevision("Source changed during editing")
    publish_copy(output, result.data)
    return result
