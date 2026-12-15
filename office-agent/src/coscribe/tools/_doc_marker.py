"""Read a Doc’s Markdown marker and block boundaries without importing a format adapter."""

from __future__ import annotations

import hashlib
import re
from typing import Any

MARKER_KEY = "coscribe"
MARKER_VALUE = "doc"


def doc_front_matter(lines: list[str]) -> tuple[dict[str, Any], int]:
    """The head's values and how many lines it takes; none when the file does not open with one."""
    if not lines or lines[0].strip().lstrip("﻿") != "---":
        return {}, 0
    for end in range(1, len(lines)):
        if lines[end].strip() == "---":
            import yaml

            try:
                head = yaml.safe_load("".join(lines[1:end])) or {}
            except yaml.YAMLError:
                return {}, 0
            return (head if isinstance(head, dict) else {}), end + 1
    return {}, 0


def is_doc(source: str) -> bool:
    meta, _ = doc_front_matter(source.splitlines(keepends=True))
    return str(meta.get(MARKER_KEY, "")).lower() == MARKER_VALUE


def version_of(data: bytes) -> str:
    return version_from_digest(hashlib.sha256(data).hexdigest())


def version_from_digest(sha256: str) -> str:
    """The editor version derived from the full digest captured at reservation."""
    return sha256[:32]


CALLOUTS = ("NOTE", "TIP", "IMPORTANT", "WARNING", "CAUTION")

_CALLOUT = re.compile(rf"^>\s*\[!({'|'.join(CALLOUTS)})\]\s*$", re.IGNORECASE)
_KINDS = {
    "heading_open": "heading",
    "paragraph_open": "paragraph",
    "bullet_list_open": "list",
    "ordered_list_open": "list",
    "table_open": "table",
    "blockquote_open": "quote",
    "hr": "rule",
    "html_block": "html",
    "code_block": "code",
    "fence": "code",
}


def _block_text(lines: list[str], start: int, end: int) -> str:
    return "".join(lines[start:end]).rstrip("\r\n")


def _kind(token: Any, lines: list[str], start: int, end: int) -> str:
    kind = _KINDS[token.type]
    if kind == "quote" and _CALLOUT.match(lines[start].strip()):
        return "callout"
    if token.type == "fence" and token.info.strip().split(" ")[0].lower() == "chart":
        return "chart"
    if kind == "code" and end <= start:
        return "other"
    return kind


def doc_blocks(lines: list[str], body_start: int) -> list[tuple[str, int, int, str]]:
    """One block mapping for both the Doc editor and comment anchors during a move."""
    from markdown_it import MarkdownIt

    tokens = MarkdownIt("commonmark").enable("table").parse("".join(lines[body_start:]))
    found: list[tuple[int, int, str]] = []
    for token in tokens:
        if token.level != 0 or not token.map or token.nesting < 0 or token.type not in _KINDS:
            continue
        start, end = body_start + token.map[0], body_start + token.map[1]
        # A list's range runs on over the blank lines after it; they separate blocks, not belong.
        while end > start + 1 and not lines[end - 1].strip():
            end -= 1
        found.append((start, end, _kind(token, lines, start, end)))
    covered = {n for start, end, _ in found for n in range(start, end)}
    # Lines markdown-it consumes without a token (a link reference definition) are still the
    # person's text: they become a block of their own, so no non-blank line is ever outside one.
    run: list[int] = []
    for n in range(body_start, len(lines)):
        if n not in covered and lines[n].strip():
            run.append(n)
            continue
        if run:
            found.append((run[0], run[-1] + 1, "other"))
            run = []
    if run:
        found.append((run[0], run[-1] + 1, "other"))
    found.sort()
    return [(kind, s, e, _block_text(lines, s, e)) for s, e, kind in found]
