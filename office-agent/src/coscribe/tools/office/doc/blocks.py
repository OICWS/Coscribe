"""A Doc (decision 0025) read as blocks and changed one block at a time.

A Doc is a markdown file marked `coscribe: doc` in its front matter. Each block keeps the lines it
covers, and an edit rewrites only those lines: a person's save never reformats what coscribe
wrote, and coscribe's next edit applies to text that is still there. A block that changed since the
caller read it is refused, as a Word file saved since the model last read it is (decision 0019).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..._doc_marker import CALLOUTS as CALLOUTS
from ..._doc_marker import (
    MARKER_KEY,
    MARKER_VALUE,
    doc_blocks,
    doc_front_matter,
    doc_lines,
    is_blank,
)


class NotADoc(ValueError):
    """The file has no `coscribe: doc` marker, so it is not one of the app's documents."""


class BlocksRefused(ValueError):
    """An edit that cannot be applied; the text says why and is safe to show."""


@dataclass(frozen=True)
class Block:
    index: int
    kind: str
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class Doc:
    meta: dict[str, Any]
    blocks: list[Block]
    body_start: int
    source: str = field(repr=False)


@dataclass(frozen=True)
class Replace:
    index: int
    expected: str
    text: str


@dataclass(frozen=True)
class Insert:
    after: int
    text: str


@dataclass(frozen=True)
class Delete:
    index: int
    expected: str


Edit = Replace | Insert | Delete


def read_doc(source: str, *, require_marker: bool = True) -> Doc:
    lines = doc_lines(source)
    meta, body_start = doc_front_matter(lines)
    if require_marker and str(meta.get(MARKER_KEY, "")).lower() != MARKER_VALUE:
        raise NotADoc("This file is not a Doc")
    blocks = [Block(i, *parts) for i, parts in enumerate(doc_blocks(lines, body_start))]
    return Doc(meta, blocks, body_start, source)


def _eol(source: str) -> str:
    return next((eol for eol in ("\r\n", "\n", "\r") if eol in source), "\n")


def _as_lines(text: str, eol: str) -> list[str]:
    plain = text.replace("\r\n", "\n").rstrip("\n")
    return [line + eol for line in plain.split("\n")]


def _check_expected(block: Block, expected: str) -> None:
    if block.text != expected:
        raise BlocksRefused(f"Block {block.index} changed since it was read")


def _blank_run_after(lines: list[str], end: int) -> int:
    while end < len(lines) and is_blank(lines[end]):
        end += 1
    return end


def _deleted_lines(doc: Doc, lines: list[str], index: int, deleted: set[int]) -> tuple[int, int]:
    """A block goes with the blank lines after it. The first of the blocks deleted at the end takes
    those before it instead, so the file does not end in them; the others of that run keep to their
    own lines, or two deletions would claim the same ones."""
    block, count = doc.blocks[index], len(doc.blocks)
    start = block.start
    if all(later in deleted for later in range(index, count)) and index - 1 not in deleted:
        while start > doc.body_start and is_blank(lines[start - 1]):
            start -= 1
        # Nothing is left before it: the blank lines under the front matter stay.
        if start == doc.body_start:
            start = block.start
    return start, block.end if index == count - 1 else _blank_run_after(lines, block.end)


def _ranges(doc: Doc, edits: list[Edit]) -> list[tuple[int, int, list[str]]]:
    """Each edit as the lines it replaces (start, end) and the lines that take their place."""
    lines = doc_lines(doc.source)
    eol = _eol(doc.source)
    blocks = doc.blocks
    changed: set[int] = set()
    deleted = {edit.index for edit in edits if isinstance(edit, Delete)}
    ranges: list[tuple[int, int, list[str]]] = []
    for edit in edits:
        index = edit.after if isinstance(edit, Insert) else edit.index
        if not -1 <= index < len(blocks) or (index == -1 and not isinstance(edit, Insert)):
            raise BlocksRefused(f"There is no block {index}")
        if isinstance(edit, Insert):
            continue
        if index in changed:
            raise BlocksRefused(f"Block {index} is edited twice in one save")
        changed.add(index)
        _check_expected(blocks[index], edit.expected)
        block = blocks[index]
        if isinstance(edit, Replace):
            ending = lines[block.end - 1][len(lines[block.end - 1].rstrip("\r\n")) :]
            new = _as_lines(edit.text, eol)
            new[-1] = new[-1].rstrip("\r\n") + ending
            ranges.append((block.start, block.end, new))
        else:
            ranges.append((*_deleted_lines(doc, lines, index, deleted), []))
    for edit in edits:
        if not isinstance(edit, Insert):
            continue
        if edit.after in deleted:
            raise BlocksRefused(f"Block {edit.after} is deleted in the same save")
        position = blocks[edit.after].end if edit.after >= 0 else doc.body_start
        new = _as_lines(edit.text, eol)
        if edit.after >= 0:
            before = [] if lines[position - 1].endswith(("\n", "\r")) else [eol]
            new = [*before, eol, *new]
        if position < len(lines) and not is_blank(lines[position]):
            new = [*new, eol]
        elif edit.after < 0 and position < len(lines):
            new = [*new, eol] if blocks and blocks[0].start == position else new
        ranges.append((position, position, new))
    return ranges


def apply_edits(source: str, edits: list[Edit]) -> str:
    """The source with every edit applied, or `BlocksRefused` and nothing changed.

    Every edit names the block it means by its index in the read the caller holds, and a replace
    or delete carries the text the caller read there, so an edit that arrives after the block
    changed is refused rather than written over it.
    """
    doc = read_doc(source)
    lines = doc_lines(doc.source)
    ranges = _ranges(doc, edits)
    spans = sorted((r for r in ranges if r[0] != r[1]), key=lambda r: r[0])
    for before, after in zip(spans, spans[1:], strict=False):
        if before[1] > after[0]:
            raise BlocksRefused("Two edits touch the same lines")
    # From the bottom up, so the line numbers of the edits still to apply stay true; at one
    # position a replacement goes before the insertion that sits at its first line.
    for start, end, new in sorted(ranges, key=lambda r: (r[0], r[1] != r[0]), reverse=True):
        lines[start:end] = new
    return "".join(lines)
