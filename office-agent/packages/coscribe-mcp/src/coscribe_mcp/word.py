"""Local inspection and revision-bound copies of Word paragraphs and forms."""

from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

import anyio
import coscribe_docx
from coscribe_docx import MAX_FIELDS, MAX_PARAGRAPHS, MAX_TEXT
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, StrictInt

from .workspace import scoped_file, scoped_output

_DOCX = frozenset({".docx"})


class Replacement(BaseModel, extra="forbid", strict=True):
    paragraph: Annotated[StrictInt, Field(ge=1)]
    old_text: Annotated[str, Field(min_length=1, max_length=MAX_TEXT)]
    new_text: Annotated[str, Field(max_length=MAX_TEXT)]


class Answer(BaseModel, extra="forbid", strict=True):
    name: str
    old_value: str | bool
    new_value: str | bool
    place: str | None = None


def _inspect(root: Path, path: str, offset: int, limit: int, form: bool) -> dict[str, Any]:
    source = scoped_file(root, path, _DOCX)
    try:
        inspect = coscribe_docx.inspect_form_file if form else coscribe_docx.inspect_file
        snapshot = inspect(source, offset=offset, limit=limit)
    except coscribe_docx.EditRefused as exc:
        raise ToolError(str(exc)) from None
    except Exception:
        # Parser errors can include the full path and text from the document.
        raise ToolError("Cannot inspect this Word file. Check the .docx format and size.") from None
    return {"ok": True, **asdict(snapshot)}


def _edit(
    root: Path,
    path: str,
    output: str,
    revision: str,
    operations: list[Replacement] | list[Answer],
) -> dict[str, Any]:
    source = scoped_file(root, path, _DOCX)
    target = scoped_output(root, output, ".docx")
    try:
        if isinstance(operations[0], Answer):
            answers = [coscribe_docx.FormAnswer(**op.model_dump()) for op in operations]
            result = coscribe_docx.fill_copy(source, target, revision, answers)
        else:
            batch = [coscribe_docx.ParagraphReplacement(**op.model_dump()) for op in operations]
            result = coscribe_docx.edit_copy(source, target, revision, batch)
    except FileExistsError:
        raise ToolError("Choose a new Word output file. The destination already exists.") from None
    except coscribe_docx.EditRefused as exc:
        raise ToolError(str(exc)) from None
    except Exception:
        raise ToolError(
            "Could not verify or save the Word copy. Check the file, text and output folder."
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
    async def inspect_docx(
        path: str,
        offset: Annotated[StrictInt, Field(ge=0)] = 0,
        limit: Annotated[StrictInt, Field(ge=1, le=MAX_PARAGRAPHS)] = MAX_PARAGRAPHS,
    ) -> dict[str, Any]:
        """Read a .docx revision and exact paragraph text with body and table locations.

        Use a path relative to the shared folder. Follow next_offset until null, keeping
        one revision. A page holds up to 100 paragraphs and 32,000 characters. The returned
        paragraph number can differ from its position on the page. A reason on the
        file or paragraph, or missing or empty text, rules out a paragraph edit.
        """
        return await anyio.to_thread.run_sync(_inspect, root, path, offset, limit, False)

    @server.tool(
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
    )
    async def edit_docx(
        path: str,
        output: str,
        revision: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")],
        operations: Annotated[list[Replacement], Field(min_length=1, max_length=MAX_PARAGRAPHS)],
    ) -> dict[str, Any]:
        """Replace inspected text in a new .docx copy and verify the saved paragraphs.

        Use relative paths and a fresh output. From inspect_docx take one revision,
        each one-based paragraph number and its entire non-empty text as old_text.
        Supply the whole new_text once per target. The batch allows 100 paragraphs
        and 32,000 characters each for originals and replacements. Inspect the copy
        and check its revision and intended text. A refusal stops the batch.
        """
        return await anyio.to_thread.run_sync(_edit, root, path, output, revision, operations)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def inspect_docx_form(
        path: str,
        offset: Annotated[StrictInt, Field(ge=0)] = 0,
        limit: Annotated[StrictInt, Field(ge=1, le=MAX_FIELDS)] = MAX_FIELDS,
    ) -> dict[str, Any]:
        """Read a .docx revision and locate body form fields, check boxes and locks.

        Use a relative path. Follow next_offset until null at one revision. A page
        holds up to 100 fields and 32,000 characters of names, values and choices.
        Read the exact name, place, displayed value or boolean state and any reason.
        A file or field refusal rules out filling it.
        """
        return await anyio.to_thread.run_sync(_inspect, root, path, offset, limit, True)

    @server.tool(
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
    )
    async def fill_docx_form(
        path: str,
        output: str,
        revision: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")],
        operations: Annotated[list[Answer], Field(min_length=1, max_length=MAX_FIELDS)],
    ) -> dict[str, Any]:
        """Fill inspected Word form fields in a new .docx copy and verify the stored answers.

        Use relative paths and a fresh output. From inspect_docx_form take one revision
        and each exact name, place and old_value, including prompt text. Always pass
        place for repeated or empty names. Supply new_value as a boolean for a check
        box or text for other fields. Use an exact list choice or a YYYY-MM-DD date.
        Supply up to 100 answers and 32,000 characters. A refusal stops the batch.
        Inspect the copy and check its revision and each displayed answer.
        """
        return await anyio.to_thread.run_sync(_edit, root, path, output, revision, operations)
