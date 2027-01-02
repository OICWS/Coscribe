"""The private location is shared by every scope, even tools built before a save."""

import os
from collections.abc import Iterator
from pathlib import Path
from threading import Lock

FOLDER = "file-history"
_stores: frozenset[Path] = frozenset()
_lock = Lock()


def database(state: Path) -> Path:
    return state / FOLDER / "file-history.sqlite"


def register(state: Path) -> Path:
    global _stores
    folder = state.resolve() / FOLDER
    with _lock:
        if folder not in _stores:
            _stores = _stores | {folder}
    return folder


def hidden(path: Path, *, contents: bool = False) -> bool:
    try:
        canonical = path.resolve()
    except (OSError, RuntimeError, ValueError):
        return True
    stores = _stores
    return (
        canonical in stores
        or any(parent in stores for parent in canonical.parents)
        or (contents and any(store.is_relative_to(canonical) for store in stores))
    )


def check(path: Path, *, contents: bool = False) -> None:
    if hidden(path, contents=contents):
        raise PermissionError("Private application storage is unavailable.")


def walk(base: Path) -> Iterator[tuple[str, list[str], list[str]]]:
    """Prune before descending or reporting partial search results."""
    check(base)
    for folder, dirs, names in os.walk(base):
        here = Path(folder)
        dirs[:] = [name for name in dirs if not hidden(here / name)]
        yield folder, dirs, [name for name in names if not hidden(here / name)]
