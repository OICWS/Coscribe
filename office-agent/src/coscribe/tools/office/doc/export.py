"""A Doc written out as the markdown subset Word's writer takes, for the export to Word: what that
subset cannot hold is written as the nearest thing it can (decision 0025)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .blocks import Block, read_doc
from .files import read_doc_source

if TYPE_CHECKING:
    from markdown_it.token import Token

_ALERT = re.compile(r"^>\s*\[!(\w+)\]\s*$")
_PICTURE = re.compile(r"!\[([^\]]*)\]\(([^)]*)\)")
_Picture = Callable[[str, str], str | None]
_FENCE = re.compile(r"^\s*(```|~~~)")
# Word's subset knows `-`/`*` bullets and `1.` numbers; a list the editor shows with `+` or `1)`
# would otherwise come out as one run-on paragraph.
_PLUS_BULLET = re.compile(r"^(\s*)\+(?=\s)", re.MULTILINE)
_PAREN_NUMBER = re.compile(r"^(\s*\d+)\)(?=\s)", re.MULTILINE)
_TASK = re.compile(r"^(\s*(?:[-*+]|\d+[.)]))\s+\[([ xX])\]\s+", re.MULTILINE)


def _piped(line: str) -> str:
    # Word's subset reads a table row only between outer pipes, which Markdown lets a row leave out.
    row = line.strip()
    if not row.startswith("|"):
        row = "| " + row
    if not row.endswith("|") or row.endswith("\\|"):
        row += " |"
    return row


def _callout(text: str) -> str:
    head, *rest = text.splitlines()
    alert = _ALERT.match(head.strip())
    kind = alert[1].upper() if alert else "NOTE"
    body = [re.sub(r"^\s{0,3}>\s?", "", line) for line in rest]
    return f"§callout:{kind}:{kind.capitalize()}§\n\n" + "\n".join(body).strip() + "\n\n§/callout§"


def _chart(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip() and not _FENCE.match(line)]
    kind, _, title = (lines[0].strip() if lines else "").partition(" ")
    table = "\n".join(_piped(line) for line in lines[1:])
    title = title.strip() or kind.capitalize() + " chart"
    # The writer turns the table that follows the marker into the chart's data.
    return f"§chart:{kind}:{title.replace('§', '')}§\n\n{table}" if table else f"**{title}**"


def _paragraph(text: str) -> str:
    """Keep the original inline markup, changing only the breaks Markdown recognises."""
    from markdown_it import MarkdownIt
    from markdown_it.rules_inline import StateInline, escape, newline

    text = text.replace("\r\n", "\n")
    hard: set[int] = set()

    def record_break(state: StateInline, silent: bool) -> bool:
        # Code spans consume their own newlines before either rule can see them.
        pos = state.pos
        if state.src.startswith("\\\n", pos):
            escape(state, silent)
            pos += 1
        elif not newline(state, silent):
            return False
        if not silent and state.tokens[-1].type == "hardbreak":
            hard.add(pos)
        return True

    parser = MarkdownIt("commonmark")
    parser.inline.ruler.before("newline", "word_break", record_break)
    parser.parseInline(text)
    parts = []
    offset = 0
    for line in text.split("\n"):
        offset += len(line)
        if offset in hard:
            parts.append(line.removesuffix("\\").strip() + "\n")
        else:
            parts.append(line.strip() + " ")
        offset += 1
    return "".join(parts).rstrip()


_CONTAINERS = {"bullet_list": "bullet", "ordered_list": "number", "blockquote": "quote"}


def _nested_table(tokens: Iterator[tuple[int, Token]]) -> str:
    """Consume one table so its cells reach the Word table writer together."""
    rows: list[str] = []
    cells: list[str] = []
    for _, token in tokens:
        if token.type == "table_close":
            break
        if token.type == "inline":
            cells.append(token.content.replace("|", r"\|"))
        elif token.type == "tr_close":
            rows.append("| " + " | ".join(cells) + " |")
            if len(rows) == 1:
                rows.append("|" + " --- |" * len(cells))
            cells.clear()
    return "\n".join(rows)


def _outline(block: Block, text: str) -> str | None:
    """Carry the parser's structure across the writer's indentation-blind subset."""
    from markdown_it import MarkdownIt

    tokens = MarkdownIt("commonmark").enable("table").parse(text)
    if block.kind == "heading":
        level = int(tokens[0].tag[1:])
        title = " ".join(tokens[1].content.splitlines())
        if level <= 3:
            return "#" * level + " " + title
        return f"§heading:{level}:{json.dumps(title, ensure_ascii=False)}§"
    if block.kind == "list" and not any(
        t.type == "heading_open" or (t.level and t.type.removesuffix("_open") in _CONTAINERS)
        for t in tokens
    ):
        return None  # Flat lists already have a representation in the subset.

    out: list[str] = []
    stack: list[tuple[str, int]] = []
    stream = enumerate(tokens)
    for i, token in stream:
        name, _, edge = token.type.rpartition("_")
        if name in _CONTAINERS:
            if edge == "open":
                stack.append((_CONTAINERS[name], i))
            else:
                stack.pop()
        elif token.type == "table_open":
            out.append(_nested_table(stream))
        elif token.type == "inline" and stack:
            kind, group = stack[-1]
            # A second paragraph in the same item continues it without another number.
            if kind != "quote" and tokens[i - 2].type != "list_item_open":
                kind = "indent"
            body = _paragraph(token.content) if "\n" in token.content else token.content
            encoded = json.dumps(body, ensure_ascii=False)
            tag = tokens[i - 1].tag
            heading_tag = tag if tokens[i - 1].type == "heading_open" else ""
            out.append(f"§{kind}:{len(stack)}:{block.index}.{group}:{heading_tag}{encoded}§")
        elif token.type in ("code_block", "fence"):
            code = json.dumps(token.content.removesuffix("\n"), ensure_ascii=False)
            out.append(f"§code:{code}§")
    return "\n\n".join(out)


def _html_text(text: str) -> str | None:
    from lxml import html

    root = html.fragment_fromstring(text, create_parent=True)
    for node in root.xpath(".//script|.//style|.//template"):
        node.drop_tree()
    for node in root.iterdescendants():
        if node.tag in html.defs.block_tags or node.tag == "br":
            node.text = "\n" + (node.text or "")
            node.tail = "\n" + (node.tail or "")
    lines = (line.strip() for line in root.text_content().splitlines())
    plain = "\n".join(line for line in lines if line)
    # Use the writer's literal run so Markdown-looking HTML text stays literal.
    return f"§code:{json.dumps(plain, ensure_ascii=False)}§" if plain else None


def _inlines(text: str, picture: _Picture | None, env: dict[str, Any]) -> str:
    if "![" not in text and not ("references" in env and "[" in text):
        return text
    from markdown_it import MarkdownIt
    from markdown_it.rules_inline import StateInline, image, link

    spans: list[tuple[int, int, str]] = []

    def record_link(state: StateInline, silent: bool) -> bool:
        start, first = state.pos, len(state.tokens)
        parsed = link(state, silent)
        if not parsed or silent or state.src != text:
            return parsed
        opening = next(t for t in state.tokens[first:] if t.type == "link_open")
        if "label" in opening.meta:
            # Keep the caption, replacing only the reference with the resolved destination.
            end = state.md.helpers.parseLinkLabel(state, start, True) + 1
            href = str(opening.attrGet("href")).replace("(", "%28").replace(")", "%29")
            spans.append((end, state.pos, f"({href})"))
        return True

    def record_image(state: StateInline, silent: bool) -> bool:
        start = state.pos
        parsed = image(state, silent)
        if silent or state.src != text:
            return parsed
        if parsed:
            token = state.tokens[-1]
            src, alt = str(token.attrGet("src") or ""), token.content
        elif legacy := _PICTURE.match(text, start):
            # Earlier Docs can contain an unescaped space in the side folder name.
            alt, src = legacy.groups()
            state.pos = legacy.end()
        else:
            return False
        marker = picture(src, alt) if picture else None
        note = f"[Picture: {alt}]" if alt else "[Picture]"
        spans.append((start, state.pos, marker or note))
        return True

    parser = MarkdownIt("commonmark", {"store_labels": True})
    parser.inline.ruler.at("image", record_image)
    parser.inline.ruler.at("link", record_link)
    parser.parseInline(text, env)
    for start, end, replacement in reversed(spans):
        text = text[:start] + replacement + text[end:]
    return text


def _block(block: Block, picture: _Picture | None, env: dict[str, Any]) -> str | None:
    text = block.text
    if block.kind == "callout":
        return _callout(_inlines(text, picture, env))
    if block.kind == "chart":
        return _chart(text)
    if block.kind == "rule":
        return "§rule§"
    if block.kind == "code":
        from markdown_it import MarkdownIt

        # Keep code literal, including blank lines and Markdown-looking text.
        code = MarkdownIt("commonmark").parse(text)[0].content.removesuffix("\n")
        return f"§code:{json.dumps(code, ensure_ascii=False)}§"
    if block.kind == "html":
        return _html_text(text)
    if block.kind == "other":
        return None
    if block.kind == "table":
        text = "\n".join(_piped(line) for line in text.splitlines() if line.strip())
    if block.kind == "list":
        text = _PAREN_NUMBER.sub(r"\1.", _PLUS_BULLET.sub(r"\1-", text))
    text = _inlines(text, picture, env)
    if block.kind == "paragraph" and "\n" in text:
        paragraph = _paragraph(text)
        if "\n" in paragraph:
            return f"§lines:{json.dumps(paragraph, ensure_ascii=False)}§"
    text = _TASK.sub(lambda m: f"{m[1]} {'☐' if m[2] == ' ' else '☑'} ", text)
    if block.kind in ("heading", "list", "quote"):
        outline = _outline(block, text)
        if outline is not None:
            return outline
    return text


def docx_markdown(
    source: str | Path, *, picture: _Picture | None = None, expected: str | None = None
) -> str:
    """The Doc's body as the subset `WriteDocument` takes, with marker paragraphs for what the
    subset cannot say: a callout framed in its colour, a chart drawn natively from its table, a
    task item with its box. Missing pictures keep a bracketed note."""
    from markdown_it import MarkdownIt

    if isinstance(source, Path):
        source = read_doc_source(source, expected)
    doc = read_doc(source)
    env: dict[str, Any] = {}
    if "]:" in source:
        # References can follow their uses, including in another block.
        body = "".join(source.splitlines(keepends=True)[doc.body_start :])
        MarkdownIt("commonmark").enable("table").parse(body, env)
    parts = [part for block in doc.blocks if (part := _block(block, picture, env))]
    return "\n\n".join(parts) + "\n"
