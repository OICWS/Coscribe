"""Read a Doc’s Markdown marker and block boundaries without importing a format adapter."""

from __future__ import annotations

import hashlib
import io
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from markdown_it import MarkdownIt
    from markdown_it.rules_block import StateBlock
    from markdown_it.token import Token

MARKER_KEY = "coscribe"
MARKER_VALUE = "doc"


def doc_lines(source: str) -> list[str]:
    """The lines Markdown sees, endings kept. `str.splitlines` also breaks at a form feed, U+0085
    and U+2028, which are text to the parser, so its line numbers would name other lines."""
    return io.StringIO(source, newline="").readlines()


def is_blank(line: str) -> bool:
    """Blank to Markdown: other white space (a no-break space) is a paragraph of its own."""
    return not line.strip(" \t\r\n")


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
    meta, _ = doc_front_matter(doc_lines(source))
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


# A picture whose address has spaces or parentheses that were not escaped, as the editor once wrote.
_LOOSE_PICTURE = re.compile(r"!\[([^\]\n]*)\]\(([^)\n]*)\)")
ASSET_NAME = r"[\w-][\w.-]*"


def own_picture(src: str, folder: str) -> str | None:
    """The file name when `src`, as the parser or the editor gives it, is a picture in the Doc's
    side folder. A parser percent-encodes an address, and a folder name can itself hold what looks
    like an encoded character, so the folder is recognised in each of those spellings."""
    from urllib.parse import unquote

    from markdown_it.common.normalize_url import normalizeLink

    written, _, name = src.rpartition("/assets/")
    written, name = written.removeprefix("./"), unquote(name)
    if written not in (folder, normalizeLink(folder)) and unquote(written) != folder:
        return None
    return name if re.fullmatch(ASSET_NAME, name) else None


def _all_cells(state: StateBlock, start: int, end: int, silent: bool) -> bool:
    """The parser's table, with the cells a row has beyond its header, which it would drop."""
    from markdown_it.rules_block.table import escapedSplit, getLine, table

    before = len(state.tokens)
    if not table(state, start, end, silent):
        return False
    if silent:
        return True
    parsed = state.tokens[before:]
    del state.tokens[before:]
    row: list[int] = []
    count = 0
    for token in parsed:
        if token.type == "tr_open":
            row, count = token.map or [], 0
        count += token.type in ("td_open", "th_open")
        if token.type == "tr_close" and row and row[0] > start:
            line = getLine(state, row[0]).strip()
            cells = escapedSplit(line)[1 if line.startswith("|") else 0 :]
            while cells and not cells[-1].strip():
                cells.pop()
            for cell in cells[count:]:
                state.push("td_open", "td", 1)
                inline = state.push("inline", "", 0)
                inline.map, inline.content, inline.children = row, cell.strip(), []
                state.push("td_close", "td", -1)
        state.tokens.append(token)
    return True


def doc_parser(folder: str = "") -> MarkdownIt:
    """The one Markdown parser of a Doc: its blocks, its export, its checks and its move all read
    the same tokens. `folder` is the Doc's side folder, whose name may hold what ends an address."""
    from markdown_it import MarkdownIt
    from markdown_it.rules_inline import StateInline, image

    own = re.compile(rf"!\[([^\]\n]*)\]\(({re.escape(folder)}/assets/{ASSET_NAME})\)")

    def picture(state: StateInline, silent: bool) -> bool:
        found = own.match(state.src, state.pos) if folder else None
        if not found:
            if image(state, silent):
                return True
            found = _LOOSE_PICTURE.match(state.src, state.pos)
        if not found:
            return False
        if not silent:
            token = state.push("image", "img", 0)
            token.attrs = {"src": found[2], "alt": ""}
            token.content = found[1]
            token.children = []
        state.pos = found.end()
        return True

    parser = MarkdownIt("commonmark").enable(["table", "strikethrough"])
    parser.inline.ruler.at("image", picture)
    parser.block.ruler.at("table", _all_cells, {"alt": ["paragraph", "reference"]})
    return parser


def doc_tokens(source: str, folder: str = "") -> list[Token]:
    """The body's tokens; the front matter would read as a heading."""
    lines = doc_lines(source)
    return doc_parser(folder).parse("".join(lines[doc_front_matter(lines)[1] :]))


def _block_text(lines: list[str], start: int, end: int) -> str:
    return "".join(lines[start:end]).rstrip("\r\n")


def block_kind(token: Any, lines: list[str], start: int, end: int) -> str:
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
    tokens = doc_parser().parse("".join(lines[body_start:]))
    found: list[tuple[int, int, str]] = []
    for token in tokens:
        if token.level != 0 or not token.map or token.nesting < 0 or token.type not in _KINDS:
            continue
        start, end = body_start + token.map[0], body_start + token.map[1]
        # A list's range runs on over the blank lines after it; they separate blocks, not belong.
        while end > start + 1 and is_blank(lines[end - 1]):
            end -= 1
        found.append((start, end, block_kind(token, lines, start, end)))
    covered = {n for start, end, _ in found for n in range(start, end)}
    # Lines markdown-it consumes without a token (a link reference definition) are still the
    # person's text: they become a block of their own, so no non-blank line is ever outside one.
    run: list[int] = []
    for n in range(body_start, len(lines)):
        if n not in covered and not is_blank(lines[n]):
            run.append(n)
            continue
        if run:
            found.append((run[0], run[-1] + 1, "other"))
            run = []
    if run:
        found.append((run[0], run[-1] + 1, "other"))
    found.sort()
    return [(kind, s, e, _block_text(lines, s, e)) for s, e, kind in found]
