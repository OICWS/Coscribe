"""A Doc read for an export (decision 0025): the parser's own blocks and inline tokens, as the
content a writer places. Nothing here writes Markdown for another parser to read."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from ..._chart_data import CHART_TYPES
from ..._doc_marker import CALLOUTS, block_kind, doc_lines, doc_parser
from ..doc_body import (
    BodyBlock,
    Callout,
    ChartOf,
    DocBody,
    ListOf,
    Picture,
    Rule,
    Run,
    Runs,
    Table,
    Text,
    plain,
)
from ..markdown_blocks import _is_separator_row, _split_table_row
from .blocks import read_doc
from .chart import chart_lines, parse_chart, piped
from .files import read_doc_source, side_folder

if TYPE_CHECKING:
    from markdown_it.tree import SyntaxTreeNode as Node

PictureOf = Callable[[str], bytes | None]
_ALERT = re.compile(rf"\[!({'|'.join(CALLOUTS)})\]", re.IGNORECASE)
_TASK = re.compile(r"\[([ xX])\]\s+")
_LINE_TAG = re.compile(r"<br\s*/?>", re.IGNORECASE)
_BREAKS = ("softbreak", "hardbreak")


def _html_text(source: str) -> str:
    from lxml import html

    root = html.fragment_fromstring(source, create_parent=True)
    for node in root.xpath(".//script|.//style|.//template"):
        node.drop_tree()
    for node in root.iterdescendants():
        if node.tag in html.defs.block_tags or node.tag == "br":
            node.text = "\n" + (node.text or "")
            node.tail = "\n" + (node.tail or "")
    lines = (line.strip() for line in root.text_content().split("\n"))
    return "\n".join(line for line in lines if line)


def _joined(runs: Iterable[Run]) -> Runs:
    """Neighbours of one look as one run, so a break inside bold text does not cut it in three."""
    out: list[Run] = []
    for run in runs:
        if run.picture or not out or replace(out[-1], text="") != replace(run, text=""):
            out.append(run)
        else:
            out[-1] = replace(run, text=out[-1].text + run.text)
    return tuple(run for run in out if run.text or run.picture)


class _Reader:
    def __init__(self, picture: PictureOf | None) -> None:
        self._picture = picture
        self._lists = 0

    def _inline(self, nodes: Sequence[Node], look: Run) -> list[Run]:
        runs: list[Run] = []
        for node in nodes:
            if node.type == "text":
                runs.append(replace(look, text=node.content))
            elif node.type in _BREAKS:
                runs.append(replace(look, text="\n" if node.type == "hardbreak" else " "))
            elif node.type == "code_inline":
                runs.append(replace(look, text=node.content, code=True))
            elif node.type == "html_inline":
                broken = _LINE_TAG.fullmatch(node.content)
                runs.append(replace(look, text="\n" if broken else node.content))
            elif node.type == "image":
                runs.append(self._image(node, look))
            elif node.type == "link":
                runs += self._inline(node.children, replace(look, link=str(node.attrs["href"])))
            else:
                marked = replace(
                    look,
                    bold=look.bold or node.type == "strong",
                    italic=look.italic or node.type == "em",
                    strike=look.strike or node.type == "s",
                )
                runs += self._inline(node.children, marked)
        return runs

    def _image(self, node: Node, look: Run) -> Run:
        # The label's own markup and character references are not part of what the picture shows.
        alt = plain(tuple(self._inline(node.children, Run()))) or node.content
        data = self._picture(str(node.attrs.get("src") or "")) if self._picture else None
        if data is None:
            return replace(look, text=f"[Picture: {alt}]" if alt else "[Picture]")
        return replace(look, picture=Picture(data, alt))

    def _runs(self, node: Node) -> Runs:
        """The runs of a paragraph, a heading or a table cell."""
        return _joined(run for part in node.children for run in self._inline(part.children, Run()))

    def container(self, nodes: Sequence[Node], depth: int, quote: bool) -> list[BodyBlock]:
        out: list[BodyBlock] = []
        for node in nodes:
            out += self.block(node, depth, quote)
        return out

    def block(self, node: Node, depth: int = 0, quote: bool = False) -> list[BodyBlock]:
        if node.type in ("paragraph", "heading"):
            level = int(node.tag[1:]) if node.type == "heading" else 0
            return [Text(self._runs(node), level, depth, quote=quote)]
        if node.type in ("fence", "code_block"):
            return [Text((Run(node.content.removesuffix("\n")),), depth=depth)]
        if node.type == "html_block":
            text = _html_text(node.content)
            return [Text((Run(text),), depth=depth, quote=quote)] if text else []
        if node.type == "hr":
            return [Rule()]
        if node.type == "blockquote":
            return self.container(node.children, depth + 1, True)
        if node.type == "table":
            rows = [row for part in node.children for row in part.children]
            return [Table([[self._runs(cell) for cell in row.children] for row in rows])]
        return self._list(node, depth + 1)

    def _list(self, node: Node, depth: int) -> list[BodyBlock]:
        self._lists += 1
        start = node.attrs.get("start", 1)
        of = ListOf(self._lists, node.type == "ordered_list", int(start))
        out: list[BodyBlock] = []
        for item in node.children:
            inside = self.container(item.children, depth, False)
            # The bullet or number belongs to the item's own first paragraph. An item that opens
            # with code, a table or another list keeps its number on a line of its own.
            opens = item.children[0].type if item.children else ""
            if opens in ("paragraph", "heading") and isinstance(inside[0], Text):
                # The box is read in the source: a code span or an escaped bracket is not one.
                written = item.children[0].children[0].content if opens == "paragraph" else ""
                out.append(_as_item(inside[0], of, bool(_TASK.match(written))))
                inside = inside[1:]
            else:
                out.append(Text((), depth=depth, item=of))
            out += inside
        return out

    def callout(self, node: Node, kind: str) -> Callout:
        first, *rest = node.children
        inline = first.children[0].children
        cut = next((i + 1 for i, n in enumerate(inline) if n.type in _BREAKS), len(inline))
        head = _joined(self._inline(inline[cut:], Run()))
        opening: list[BodyBlock] = [Text(head)] if head else []
        return Callout(kind, opening + self.container(rest, 0, False))


def _as_item(text: Text, of: ListOf, task: bool) -> Text:
    if task and text.runs and (box := _TASK.match(text.runs[0].text)):
        first = text.runs[0]
        words = first.text[box.end() :]
        sign = "☐ " if box[1] == " " else "☑ "
        runs = (Run(sign), replace(first, text=words), *text.runs[1:])
        return replace(text, runs=runs, item=of, task=True)
    return replace(text, item=of)


def _chart(text: str) -> list[BodyBlock]:
    try:
        chart = parse_chart(text)
    except ValueError:
        return _chart_as_table(text)
    title = chart.title or f"{chart.kind.capitalize()} chart"
    return [ChartOf(chart.kind, title, chart.categories, chart.series)]


def _chart_as_table(text: str) -> list[BodyBlock]:
    """A chart that cannot be drawn keeps its title over its figures as they are written."""
    head, *lines = chart_lines(text) or ["Chart"]
    kind, _, title = head.partition(" ")
    named = title.strip() or f"{kind.capitalize()} chart"
    name = Text((Run(named if kind.lower() in CHART_TYPES else head, bold=True),))
    rows = [_split_table_row(piped(line)) or [] for line in lines]
    if len(rows) > 1 and _is_separator_row(rows[1]):
        del rows[1]
    if not rows:
        return [name]
    return [name, Table([[(Run(cell),) for cell in row] for row in rows])]


def _words(blocks: list[BodyBlock]) -> list[str]:
    words: list[str] = []
    for block in blocks:
        if isinstance(block, Text):
            words.append(plain(block.runs))
        elif isinstance(block, Table):
            words += [plain(cell) for row in block.rows for cell in row]
        elif isinstance(block, ChartOf):
            words += [block.title, *block.categories, *block.series]
        elif isinstance(block, Callout):
            words += _words(block.body)
    return words


def doc_body(
    source: str | Path, *, picture: PictureOf | None = None, expected: str | None = None
) -> DocBody:
    """The Doc's content for a writer. `picture` gives a picture's bytes for the address the Doc
    names it by; one it does not have stays as a note in brackets. With `expected`, a file that is
    no longer that version is refused (`DocFileChanged`)."""
    from markdown_it.tree import SyntaxTreeNode

    folder = ""
    if isinstance(source, Path):
        folder = side_folder(source).name
        source = read_doc_source(source, expected)
    lines = doc_lines(source)[read_doc(source).body_start :]
    reader = _Reader(picture)
    blocks: list[BodyBlock] = []
    for node in SyntaxTreeNode(doc_parser(folder).parse("".join(lines))).children:
        opening = node.nester_tokens.opening if node.nester_tokens else node.token
        kind = block_kind(opening, lines, *(node.map or (0, 0)))
        if kind == "callout" and (alert := _ALERT.search(lines[(node.map or (0, 0))[0]])):
            blocks.append(reader.callout(node, alert[1].upper()))
        elif kind == "chart":
            blocks += _chart("".join(lines[slice(*(node.map or (0, 0)))]))
        else:
            blocks += reader.block(node)
    return DocBody(blocks, "\n".join(_words(blocks)))
