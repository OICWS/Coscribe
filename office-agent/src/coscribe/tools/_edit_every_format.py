"""Edit and MultiEdit on a Word file as on a text file (decision 0063, as in Claude Code): the
Word toolkit does the replacing, and the file tools keep read-before-edit for it."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

# The office tool that carries a format's editor names it under this attribute, so the file
# tools find it without importing the format's toolkit.
TEXT_EDITS = "coscribe_text_edits"
_EDITED = {".docx": "ReplaceDocumentText"}


def fold_office_editors(
    edit_text: Callable[..., dict[str, object]],
    edit_text_batch: Callable[..., dict[str, object]],
    office_tools: Sequence[Callable[..., Any]],
    changing: Callable[[str], Callable[[], None]],
) -> tuple[Callable[..., dict[str, object]], Callable[..., dict[str, object]]]:
    """Edit and MultiEdit that hand a format's file to its editor in `office_tools`, and a
    text file to `edit_text` / `edit_text_batch`. `changing(path)` before an editor runs, and
    what it returns after, checks and records the file the way Edit of a text file does."""
    editors: dict[str, Callable[..., dict[str, object]]] = {
        suffix: getattr(tool, TEXT_EDITS)
        for tool in office_tools
        for suffix, name in _EDITED.items()
        if tool.__name__ == name and hasattr(tool, TEXT_EDITS)
    }

    def edit_in(path: str, edits: list[dict[str, Any]]) -> dict[str, object] | None:
        editor = editors.get(Path(path).suffix.lower())
        if editor is None:
            return None
        done = changing(path)
        result = editor(path, edits)
        done()
        return result

    def edit(
        path: str, old_text: str, new_text: str, replace_all: bool = False
    ) -> dict[str, object]:
        one = {"old_text": old_text, "new_text": new_text, "replace_all": replace_all}
        result = edit_in(path, [one])
        if result is None:
            result = edit_text(path, old_text, new_text, replace_all)
        return result

    def edit_batch(path: str, edits: list[dict[str, Any]]) -> dict[str, object]:
        result = edit_in(path, edits)
        if result is None:
            result = edit_text_batch(path, edits)
        return result

    edit.__doc__, edit_batch.__doc__ = edit_text.__doc__, edit_text_batch.__doc__
    return edit, edit_batch
