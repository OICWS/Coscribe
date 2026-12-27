"""One Read for every format (decision 0063, as in Claude Code): the Word, Excel, PowerPoint and
PDF readers stay with their own toolkits, and Read picks one by the file's suffix."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from functools import wraps
from pathlib import Path
from typing import Any, Literal

from ._thumbnail import LOOK, UNASKED_PICTURE

_FORMAT_READERS = {
    ".docx": "ReadDocument", ".xlsx": "ReadSpreadsheet", ".pptx": "ReadPresentation",
    ".pdf": "ReadPdf",
}  # fmt: skip
# openpyxl opens macro workbooks and templates as it opens an .xlsx.
_SAME_AS = {".xlsm": ".xlsx", ".xltx": ".xlsx", ".xltm": ".xlsx"}
_TEXT_ARGUMENTS = {"head", "tail", "start_line"}
_FORMAT_ARGUMENTS = {
    ".docx": {"view"}, ".xlsx": {"sheet", "cell_range"},
    ".pptx": {"slide"}, ".pdf": {"start_page", "end_page"},
}  # fmt: skip


class PreviewHandles:
    """Recognize only handles issued by this toolkit, without probing private files."""

    def __init__(self) -> None:
        self._names: set[str] = set()

    def missing(self, path: str) -> str:
        if path in self._names:
            return f'This is a preview handle. Use ViewImage(path="{path}") to see it.'
        raise ValueError(f"File does not exist: {path}")

    def describe(self, result: dict[str, Any]) -> dict[str, Any]:
        # Chat cards and ReviewWork still use the original thumbnail and CSV fields.
        single = result.get("preview_path")
        names = [single] if single else result.get("preview_paths")
        if not names:
            return result
        # A deck's sheets stand for its slides: one look at a sheet instead of a reply per slide.
        sheets = result.get("contact_sheets") or []
        self._names.update([*names, *sheets])
        return {
            **result,
            "previews": [
                {"type": "preview", "handle": name, "tool": "ViewImage"}
                for name in (sheets or names)
            ],
        }

    def _normalize_result(self, result: Any) -> Any:
        if not isinstance(result, dict):
            return result
        picture = result.pop(LOOK, None)
        if picture is None:
            return self.describe(result)
        url, receipt = picture
        described = self.describe(result)
        # Named again, the handles would ask for the look the picture below already gives.
        described.pop("previews", None)
        return [
            {"type": "text", "text": json.dumps(described, ensure_ascii=False)},
            {"type": "image_url", "image_url": {"url": url}, UNASKED_PICTURE: receipt},
        ]

    def bind(self, tool: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(tool)
        def run(*args: Any, **kwargs: Any) -> Any:
            return self._normalize_result(tool(*args, **kwargs))

        return run


def fold_office_readers(
    read_text: Callable[..., str],
    office_tools: Sequence[Callable[..., Any]],
    reading: Callable[[str], Callable[[], None]],
) -> tuple[Callable[..., str], list[Callable[..., Any]]]:
    """Read for every format, and `office_tools` without the format readers it took in.
    `reading(path)` before a format reader runs, and what it returns after, records the read
    the way Read of a text file does."""
    readers = {
        suffix: tool
        for tool in office_tools
        for suffix, name in _FORMAT_READERS.items()
        if tool.__name__ == name
    }

    # Defaults of 0 and "" mean "not given": `Optional[...]` would need a noqa per argument
    # (aisuite unwraps only typing.Optional for Gemini's schema), and no 0 is a real request.
    def read(
        path: str,
        head: int = 0,
        tail: int = 0,
        start_line: int = 1,
        view: Literal["text", "structure"] = "text",
        sheet: str = "",
        slide: int = 0,
        start_page: int = 1,
        end_page: int = 0,
        cell_range: str = "",
    ) -> str:
        """Read a file under the workspace (or an allowed extra folder): a text file as it is,
        Word as markdown, Excel as markdown tables with each sheet's layout, PowerPoint slide
        by slide, PDF page by page. A picture: ViewImage shows it.

        A long result comes back cut at about 80,000 characters, with a note saying how to
        read on. Read a part instead: a text file's `head` lines from `start_line` or its last
        `tail` lines, one Excel `sheet` and `cell_range`, one PowerPoint `slide`, or PDF pages
        `start_page` to `end_page`. To find something in a long file, Grep first; to count,
        filter or sum a big file, use a script. Word's `view="structure"` lists each block's
        style, tables, pictures and each section's page, header and footer: check a document
        with it before and after an edit.

        Args:
            path: file to read, relative to the workspace root (or an allowed absolute path)
            head: text: only this many lines, from start_line
            tail: text: only the last this-many lines (not with head)
            start_line: text: the first line to read, counting from 1
            view: Word: "text" (markdown) or "structure"
            sheet: Excel: sheet name; omit for overview (large workbooks list sheets)
            cell_range: Excel: A1 rectangle (up to 1,000 cells); requires sheet
            slide: PowerPoint: the 1-based slide to read; omit for every slide
            start_page: PDF: the first page to read (1-based)
            end_page: PDF: the last page, inclusive; 0 reads through the last page
        """
        named = Path(path).suffix.lower()
        suffix = _SAME_AS.get(named, named)
        given = {
            "head": bool(head), "tail": bool(tail), "start_line": start_line != 1,
            "view": view != "text", "sheet": bool(sheet),
            "cell_range": bool(cell_range), "slide": bool(slide),
            "start_page": start_page != 1, "end_page": bool(end_page),
        }  # fmt: skip
        fits = _FORMAT_ARGUMENTS.get(suffix, _TEXT_ARGUMENTS)
        if stray := sorted(name for name, used in given.items() if used and name not in fits):
            kind = named or "this file"
            raise ValueError(f"{', '.join(stray)} does not apply to {kind}; use {sorted(fits)}.")
        if suffix not in readers:
            return read_text(path, head=head or None, tail=tail or None, start_line=start_line)
        by_format: dict[str, dict[str, Any]] = {
            ".docx": {"view": view},
            ".xlsx": {"sheet": sheet or None, "cell_range": cell_range or None},
            ".pptx": {"slide": slide or None},
            ".pdf": {"start_page": start_page, "end_page": end_page},
        }  # fmt: skip
        done = reading(path)
        text = str(readers[suffix](path, **by_format[suffix]))
        done()
        return text

    kept = [tool for tool in office_tools if tool.__name__ not in _FORMAT_READERS.values()]
    return read, kept
