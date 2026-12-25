"""Which Word, Excel and PowerPoint files a turn wrote that don't open.

A file the model wrote but the person can't open is the worst way for a turn to end: the reply
says it is done. At the end of a turn each Office file its calls wrote is opened the way the
office libraries open it, and the ones that fail go back to the model once (turn_checks.py)."""

from __future__ import annotations

import json
import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from langchain_core.messages import ToolMessage

from .messages import tool_result_value
from .tool_deferral import unwrap_use_tool_call

OFFICE_SUFFIXES = (".docx", ".xlsx", ".pptx")


# Where a call writes, the first of these it gives. Its other files (a template, a picture, the
# source of a copy, the `path` that `save_as` leaves alone) are only read.
_DESTINATIONS = ("save_as", "output_path", "destination", "path")


def _destinations(args: dict[str, Any]) -> list[Any]:
    key = next((key for key in _DESTINATIONS if args.get(key)), None)
    if key is None:
        return []
    # A conversion that names no output saves beside its source, under the new suffix.
    if key == "path" and isinstance(args.get("to_format"), str):
        suffix = args["to_format"].strip().lower().lstrip(".")
        return [f"{str(args['path']).rpartition('.')[0]}.{suffix}"]
    return [args[key]]


def _saved_copy(message: ToolMessage) -> str | None:
    """Where a write that would have lost something put its result, beside the file it was told."""
    if '"saved_as_copy"' not in str(message.content):
        return None
    result = tool_result_value(message.content)
    return result.get("path") if isinstance(result, dict) and result.get("saved_as_copy") else None


def written_files(
    turn: Sequence[Any], writers: set[str], suffixes: tuple[str, ...] = OFFICE_SUFFIXES
) -> list[str]:
    """The files of these kinds that this turn's writing calls saved without failing, and those a
    script reported in its result's `files_written`, in order and once each."""

    def matching(values: Any) -> list[str]:
        return [v for v in values if isinstance(v, str) and v.lower().endswith(suffixes)]

    # A call that failed wrote nothing, and the file it named may be one the person had already.
    failed = {m.tool_call_id for m in turn if isinstance(m, ToolMessage) and m.status == "error"}
    copies = {m.tool_call_id: _saved_copy(m) for m in turn if isinstance(m, ToolMessage)}
    paths: list[str] = []
    for message in turn:
        for call in getattr(message, "tool_calls", None) or []:
            name, args = unwrap_use_tool_call(call["name"], call.get("args") or {})
            if name in writers and call.get("id") not in failed:
                copy = copies.get(call.get("id"))
                paths += matching([copy] if copy else _destinations(args))
        if isinstance(message, ToolMessage) and "files_written" in str(message.content):
            try:
                result = json.loads(str(message.content))
            except ValueError:
                continue
            if isinstance(result, dict):
                paths += matching(result.get("files_written") or [])
    return list(dict.fromkeys(paths))


def confirmed_writes(turn: Sequence[Any]) -> list[str]:
    """The files that a result of this turn shows as written: their bytes or their time differ from
    before (`what_changed`, `files_written`), or they are the copy a write says it made. A call's
    own arguments don't show it: some calls of a writing tool only look at the file they name."""
    paths: list[Any] = []
    for message in turn:
        if not isinstance(message, ToolMessage) or message.status == "error":
            continue
        result = tool_result_value(message.content)
        if not isinstance(result, dict):
            continue
        if result.get("saved_as_copy"):
            paths.append(result.get("path"))
            continue
        for key in ("files_written", "what_changed"):
            listed = result.get(key)
            for entry in listed if isinstance(listed, list) else []:
                paths.append(entry.get("file") if isinstance(entry, dict) else entry)
    return list(dict.fromkeys(p for p in paths if isinstance(p, str)))


def why_it_does_not_open(path: Path) -> str | None:
    """None when the file opens; else what went wrong, in the library's words."""
    from coscribe_xlsx import open_workbook
    from docx import Document
    from docx.opc.exceptions import PackageNotFoundError as DocxPackageNotFound
    from pptx import Presentation
    from pptx.exc import PackageNotFoundError as PptxPackageNotFound

    failures = (
        OSError,
        ValueError,
        KeyError,
        SyntaxError,  # lxml's XMLSyntaxError
        zipfile.BadZipFile,
        DocxPackageNotFound,
        PptxPackageNotFound,
    )
    try:
        with zipfile.ZipFile(path) as archive:
            corrupt = archive.testzip()
        if corrupt:
            return f"the part {corrupt} is corrupt"
        suffix = path.suffix.lower()
        if suffix == ".docx":
            Document(str(path))
        elif suffix == ".xlsx":
            open_workbook(path, read_only=True).close()
        else:
            Presentation(str(path))
    except failures as exc:
        return f"{type(exc).__name__}: {exc}"[:300]
    return None


def broken_office_files(
    turn: Sequence[Any], writers: set[str], resolve_file: Callable[[str], Path]
) -> list[str]:
    """`path: why` for each Office file this turn wrote that exists and doesn't open."""
    broken = []
    for name in written_files(turn, writers):
        try:
            path = resolve_file(name)
        except (OSError, ValueError):
            continue
        if not path.is_file():
            continue
        why = why_it_does_not_open(path)
        if why:
            broken.append(f"- {name}: {why}")
    return broken
